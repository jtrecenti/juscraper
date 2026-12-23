"""O reCAPTCHA v3 que o eSAJ confere na busca do ``cpopg`` (o TJMS), com o token gerado num Chrome comum.

O formulário do ``cpopg`` com reCAPTCHA manda na busca dois campos a mais:
``recaptcha_response_token``, o token do reCAPTCHA v3 (``action: 'consulta'``),
e ``uuidCaptcha``, o identificador que ``captchaControleAcesso.do`` dá à
sessão. Sem um dos dois, ou com o token já usado, o eSAJ devolve o próprio
formulário, com HTTP 200: sem o ``uuidCaptcha``, sem mensagem; com ele, com a
mensagem "Esta página é protegida por reCAPTCHA e ocorreu um problema de
validação". Sondagem do TJMS em 23/12/2026, de rede residencial:

- o token gerado no Chrome da máquina, aberto como processo comum
  (:mod:`juscraper.core.token_no_navegador`), vale na busca feita por
  ``requests``, sem desafio, em 0,2 s a 16 s;
- o ``uuidCaptcha`` fica preso à sessão HTTP que o pediu (na sessão de outro,
  a busca é recusada) e serve para várias buscas dela;
- o reCAPTCHA v3 dá uma nota ao navegador, que cai com a pressa: com 2 s
  entre as buscas, 10 de 10 deram certo; com 4 s, 40 de 40; em rajada (menos
  de 1 s), 1 de 10, também com sessão nova a cada busca. A busca seguinte à
  recusa, 4 s depois, passou.

Por isso cada busca leva um token novo, pedido a :data:`INTERVALO_ENTRE_TOKENS`
ou mais do anterior, e a recusa é tentada de novo com outro token e outro
``uuidCaptcha``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import ClassVar
from weakref import WeakKeyDictionary

import requests

from ...core.corpo_json import exigir_json
from ...core.exceptions import BotChallengeBlockedError, InvalidJSONResponseError, PaginaInesperadaError
from ...core.failures import falha_propaga
from ...core.html import HtmlElement, css_first
from ...core.intervalo import IntervaloEntrePedidos
from ...core.token_no_navegador import CaptchaNaPagina, gerador_de_token
from .processo import mensagem_do_esaj
from .tentativas import TIMEOUT

# Segundos entre dois tokens, entre os 2 s e os 4 s que não tiveram recusa; ver a sondagem no topo do módulo.
INTERVALO_ENTRE_TOKENS = 3.0

_ROTA_DO_UUID = "captchaControleAcesso.do"
_MENSAGEM_DA_RECUSA = "protegida por reCAPTCHA"

# Tokens tentados numa busca antes de desistir. A recusa passou no token seguinte.
TOKENS_POR_BUSCA = 3

# A página chama ``loadCaptcha()`` ao abrir e a cada 90 s, e grava o token em
# ``#id_recaptcha_response_token``. O ``grecaptcha.execute`` pedido enquanto o
# da página corre falhou com "Timeout (n)" (23/12/2026): o gerador espera o
# token da página e troca ``loadCaptcha`` por uma função vazia, para o da
# página não correr junto com o dele.
_PRONTO = "() => window.grecaptcha && document.getElementById('id_recaptcha_response_token')?.value"
_PREPARAR = "() => { window.loadCaptcha = () => {}; }"
# A chave do site sai do ``<script>`` do reCAPTCHA da própria página (``api.js?render=<chave>``).
_EXECUTAR = """async (ms) => {
    const script = document.querySelector('script[src*="recaptcha/api.js"]');
    const chave = new URL(script.src).searchParams.get('render');
    const prazo = new Promise((_, falhar) => setTimeout(() => falhar(new Error("prazo esgotado")), ms));
    const token = new Promise((ok, falhar) => grecaptcha.ready(
        () => grecaptcha.execute(chave, {action: 'consulta'}).then(ok, falhar)));
    return await Promise.race([token, prazo]);
}"""


class RecaptchaSemTokenError(BotChallengeBlockedError):
    """O Chrome da máquina não deu o token do reCAPTCHA: desafio, janela fechada, navegador ausente.

    Como o navegador ausente no WAF (:class:`~juscraper.core.exceptions.WafChallengeError`),
    vale para o lote inteiro: encerra-o (``bloqueio_anti_bot``), em vez de
    virar a linha de cada processo e reabrir o navegador a cada um.
    """

    def __init__(self, tribunal: str, url: str, motivo: str) -> None:
        """Monta a mensagem com o ``motivo`` da falha do navegador."""
        super().__init__(
            tribunal, url, bot_manager="reCAPTCHA",
            mensagem=f"O reCAPTCHA do {tribunal} não deu o token no Chrome da máquina: {motivo}",
        )


def recaptcha_do_cpopg(url_cpopg: str, tribunal: str) -> CaptchaNaPagina:
    """O reCAPTCHA v3 do formulário do ``cpopg`` em ``url_cpopg`` (raiz do eSAJ mais a rota, como ``cpopg5/``).

    A página leva de 3 s a 14 s para gerar o próprio token (23/12/2026).
    """
    return CaptchaNaPagina(
        fonte=tribunal,
        captcha="reCAPTCHA",
        uso=f"a consulta de processos de 1º grau (cpopg) do {tribunal}",
        parametro=f'jus.scraper("{tribunal.lower()}", navegador=...)',
        url=f"{url_cpopg}open.do",
        pronto=_PRONTO,
        executar=_EXECUTAR,
        preparar=_PREPARAR,
        espera_pela_pagina=90.0,
        espera_pelo_token=60.0,
    )


class RecaptchaDoCpopg:
    """Os campos do reCAPTCHA que a busca do ``cpopg`` leva, e o reconhecimento da recusa.

    O intervalo entre os tokens fica na classe: a nota é do navegador e do
    endereço IP, e as instâncias do processo somam buscas.

    Args:
        gerar_token: Devolve um token novo do reCAPTCHA a cada chamada.
        url_cpopg: Raiz do eSAJ mais a rota do ``cpopg`` (``https://esaj.tjms.jus.br/cpopg5/``).
        tribunal: Sigla do tribunal, nas mensagens de erro.
    """

    tentativas: int = TOKENS_POR_BUSCA
    _intervalo_entre_tokens: ClassVar[IntervaloEntrePedidos] = IntervaloEntrePedidos()

    def __init__(self, gerar_token: Callable[[], str], url_cpopg: str, tribunal: str) -> None:
        """Guarda o gerador; o ``uuidCaptcha`` é pedido na primeira busca de cada sessão."""
        self._gerar_token = gerar_token
        self._url_cpopg = url_cpopg
        self._tribunal = tribunal
        # Pela sessão, e não pelo ``id``: o ``id`` de uma sessão coletada volta numa nova.
        self._uuids: WeakKeyDictionary[requests.Session, str] = WeakKeyDictionary()

    def campos(self, sessao: requests.Session, *, renovar: bool = False) -> dict[str, str]:
        """O token novo e o ``uuidCaptcha`` de ``sessao``; ``renovar`` pede outro ``uuidCaptcha``.

        Raises:
            RecaptchaSemTokenError: O Chrome não deu o token (desafio, janela
                fechada, navegador ausente ou que não abriu).
            BotChallengeBlockedError: O portal bloqueou o IP na página do formulário.
            ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
            requests.RequestException: O pedido do ``uuidCaptcha`` falhou.
            PaginaInesperadaError: A resposta não trouxe o ``uuidCaptcha``.
        """
        with self._intervalo_entre_tokens.pedido(INTERVALO_ENTRE_TOKENS):
            token = self._token()
        if renovar or sessao not in self._uuids:
            self._uuids[sessao] = self._pedir_uuid(sessao)
        return {"recaptcha_response_token": token, "uuidCaptcha": self._uuids[sessao]}

    def _token(self) -> str:
        try:
            return self._gerar_token()
        except Exception as exc:
            # O extra ausente e a instalação quebrada (``ImportError``) propagam, pela matriz de falhas.
            if falha_propaga(exc):
                raise
            raise RecaptchaSemTokenError(self._tribunal, f"{self._url_cpopg}open.do", str(exc)) from exc

    def _pedir_uuid(self, sessao: requests.Session) -> str:
        url = f"{self._url_cpopg}{_ROTA_DO_UUID}"
        resposta = sessao.post(url, data={"uuidCaptcha": ""}, timeout=TIMEOUT)
        resposta.raise_for_status()
        try:
            uuid = exigir_json(resposta, dict).get("uuidCaptcha")
        except InvalidJSONResponseError:
            # A página de erro do eSAJ no lugar do JSON: como a falta do uuid, a busca tenta de novo.
            uuid = None
        if not isinstance(uuid, str) or not uuid:
            raise PaginaInesperadaError(
                f"{self._tribunal} {_ROTA_DO_UUID}: a resposta não traz o uuidCaptcha ({resposta.text[:200]!r}).",
                tribunal=self._tribunal, etapa=_ROTA_DO_UUID, url=resposta.url,
            )
        return uuid

    @staticmethod
    def recusou(soup: HtmlElement) -> bool:
        """Diz se a busca voltou com o formulário, sem mensagem ou com a do reCAPTCHA: a recusa do token.

        Quem chama já descartou a listagem, a página do processo e a busca sem
        informações. O formulário com outra mensagem (a página de erro do
        eSAJ) não é recusa: o download refaz a busca por ela.
        """
        if css_first(soup, "form#formConsulta") is None:
            return False
        mensagem = mensagem_do_esaj(soup)
        return not mensagem or _MENSAGEM_DA_RECUSA in mensagem


@contextmanager
def recaptcha_da_busca(url_cpopg: str, tribunal: str, navegador: str | None) -> Iterator[RecaptchaDoCpopg]:
    """O :class:`RecaptchaDoCpopg` do ``cpopg`` em ``url_cpopg``, com os tokens do Chrome da máquina.

    O Chrome abre no primeiro token, e não na entrada do ``with``: o lote que
    a retomada já completou, ou de processos já baixados, não precisa dele.
    Fecha na saída.

    Args:
        url_cpopg: Raiz do eSAJ mais a rota do ``cpopg`` (``https://esaj.tjms.jus.br/cpopg5/``).
        tribunal: Sigla do tribunal.
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.
    """
    with gerador_de_token(recaptcha_do_cpopg(url_cpopg, tribunal), navegador=navegador) as gerar:
        yield RecaptchaDoCpopg(gerar, url_cpopg, tribunal)
