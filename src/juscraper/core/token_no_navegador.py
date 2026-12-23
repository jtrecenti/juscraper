"""Tokens de CAPTCHA gerados num Chrome comum, para os pedidos feitos fora dele.

Alguns portais exigem, a cada busca, o token de um CAPTCHA que entrega o
token sem desafio a um Chrome aberto como processo comum
(:mod:`juscraper.core.navegador`), com o Playwright ligado a ele só por CDP:
o hCaptcha invisível do TSE, o reCAPTCHA v3 do ``cpopg`` do TJMS e o
Cloudflare Turnstile da busca de jurisprudência do TJGO. O token
gerado na página vale também para o pedido feito por ``requests``, de modo que
o navegador serve só para gerar os tokens. Cada fonte diz, num
:class:`CaptchaNaPagina`, que página abrir, quando ela está pronta e como
pedir o token; o resto é comum.

O Playwright síncrono fica preso à thread que o abriu, e não roda dentro do
loop do Jupyter: o Chrome vive numa :class:`~.thread_interrompivel.ThreadDedicada`,
que só gera os tokens. Os pedidos ao portal e a pasta de retomada ficam na
thread de quem chama. O Chrome só abre no primeiro token; o Ctrl-C o fecha e
devolve o controle.

Toda falha do Chrome que a matriz de falhas não manda propagar sai como
:class:`TokenDoCaptchaError`, um bloqueio anti-bot: sem token, nenhuma busca
seguinte passaria, e o lote encerra em vez de reabrir o navegador a cada item.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .exceptions import BotChallengeBlockedError, ExtraAusenteError, importando_extra
from .failures import falha_vira_linha
from .navegador import SessaoDoNavegador, contexto_por_cdp, localizar_navegador, primeira_pagina
from .thread_interrompivel import ThreadDedicada

if TYPE_CHECKING:  # pragma: no cover - so o verificador de tipos le este bloco
    # Só para anotar: o Playwright é dependência opcional, importada em ``_Chrome._abrir``.
    from playwright.sync_api import Page


@dataclass(frozen=True)
class CaptchaNaPagina:
    """O CAPTCHA de um portal: a página onde ele roda e o JavaScript que pede o token.

    Attributes:
        fonte: Sigla da fonte, nas mensagens e no nome da thread (``"TSE"``).
        captcha: Nome do CAPTCHA, nas mensagens (``"hCaptcha"``).
        uso: O que precisa do navegador, na mensagem de navegador ausente
            (``"a busca de jurisprudência do TSE"``).
        parametro: Onde informar o executável (``'jus.scraper("tse", navegador=...)'``).
        url: Página do portal onde o CAPTCHA roda.
        pronto: Função JavaScript sem argumento, verdadeira quando a página
            pode gerar o token; :meth:`Page.wait_for_function` a espera.
        executar: Função JavaScript assíncrona que recebe o prazo em
            milissegundos e devolve o token, ou falha quando o prazo passa.
        preparar: Função JavaScript sem argumento, rodada uma vez depois de
            ``pronto``; ``None`` não roda nada.
        bloqueio: O bot manager do portal e o título da página com que ele
            bloqueia o IP (``("Akamai", "Access Denied")``); ``None`` não confere.
        espera_pela_pagina: Segundos para a página abrir e ficar pronta.
        espera_pelo_token: Segundos para o CAPTCHA entregar um token. Sem
            desafio, leva poucos segundos; com desafio, a promessa só se
            resolve se uma pessoa o resolver na janela.
    """

    fonte: str
    captcha: str
    uso: str
    parametro: str
    url: str
    pronto: str
    executar: str
    preparar: str | None = None
    bloqueio: tuple[str, str] | None = None
    espera_pela_pagina: float = 60.0
    espera_pelo_token: float = 60.0


class TokenDoCaptchaError(BotChallengeBlockedError, RuntimeError):
    """O Chrome da máquina não deu o token do CAPTCHA: desafio, janela fechada, navegador ausente.

    Como o navegador ausente no WAF (:class:`~juscraper.core.exceptions.WafChallengeError`),
    vale para a coleta inteira: é bloqueio anti-bot e encerra o lote
    (``bloqueio_anti_bot``), em vez de virar a linha de cada item e reabrir o
    navegador a cada um. É também ``RuntimeError``, a base do erro antes de ser bloqueio.
    """

    def __init__(self, captcha: CaptchaNaPagina, motivo: str) -> None:
        """Monta a mensagem com o ``motivo`` da falha do navegador."""
        super().__init__(
            captcha.fonte, captcha.url, bot_manager=captcha.captcha,
            mensagem=f"O {captcha.captcha} do {captcha.fonte} não deu o token no Chrome da máquina: {motivo}",
        )


@contextmanager
def gerador_de_token(captcha: CaptchaNaPagina, *, navegador: str | None = None) -> Iterator[Callable[[], str]]:
    """Dá a função que devolve um token novo de ``captcha`` a cada chamada.

    O Chrome abre no primeiro token, e não na entrada do ``with``: a coleta que
    a retomada já completou não precisa dele. Fecha na saída.

    Args:
        captcha: A página e o JavaScript do CAPTCHA da fonte.
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.

    Raises:
        ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
        BotChallengeBlockedError: O bot manager do portal bloqueou o IP.
        TokenDoCaptchaError: O CAPTCHA não entregou o token no prazo, ou o
            navegador está ausente ou não abriu.
    """
    sessao = SessaoDoNavegador()
    chrome = _Chrome(captcha, navegador, sessao)
    nome = f"{captcha.fonte.lower()}-{captcha.captcha.lower()}"
    with ThreadDedicada(nome=nome, ao_interromper=sessao.cancelar_e_fechar, ao_fim=chrome.fechar) as thread:
        yield lambda: thread.rodar(chrome.token)


class _Chrome:
    """A página do CAPTCHA aberta no Chrome da máquina; tudo roda na thread dedicada."""

    def __init__(self, captcha: CaptchaNaPagina, navegador: str | None, sessao: SessaoDoNavegador) -> None:
        self._captcha = captcha
        self._navegador = navegador
        self._sessao = sessao
        self._pilha = ExitStack()
        self._page: Page | None = None
        self._erro_do_playwright: type[Exception] = Exception

    def token(self) -> str:
        try:
            if self._page is None:
                self._page = self._abrir()
            return self._gerar_token(self._page)
        except Exception as exc:
            # Pela matriz de falhas, o extra ausente (``ImportError``) propaga, e o bloqueio do portal já
            # encerra o lote: sobem como vieram. Só a falha que viraria a linha de um item vira bloqueio.
            if not falha_vira_linha(exc):
                raise
            raise TokenDoCaptchaError(self._captcha, str(exc)) from exc

    def fechar(self) -> None:
        self._pilha.close()

    def _abrir(self) -> Page:
        captcha = self._captcha
        # Import tardio: o Playwright é dependência opcional, do extra ``navegador``.
        with importando_extra(ExtraAusenteError("playwright", "navegador", uso=captcha.uso)):
            from playwright import sync_api as playwright  # noqa: PLC0415 - extra [navegador]

        self._erro_do_playwright = playwright.Error
        executavel = localizar_navegador(self._navegador, uso=captcha.uso, parametro=captcha.parametro)
        # O Chrome que não chega a dar a página fecha já: o próximo token abre outro, e não um segundo junto dele.
        prefixo = f"juscraper-{captcha.fonte.lower()}-"
        with ExitStack() as pilha:
            chrome = contexto_por_cdp(playwright, executavel, prefixo=prefixo, sessao=self._sessao)
            contexto = pilha.enter_context(chrome)
            page = primeira_pagina(contexto)
            prazo = captcha.espera_pela_pagina * 1000
            page.goto(captcha.url, wait_until="domcontentloaded", timeout=prazo)
            if captcha.bloqueio is not None:
                bot_manager, titulo = captcha.bloqueio
                if page.title() == titulo:
                    raise BotChallengeBlockedError(captcha.fonte, captcha.url, bot_manager=bot_manager)
            page.wait_for_function(captcha.pronto, timeout=prazo)
            if captcha.preparar is not None:
                page.evaluate(captcha.preparar)
            self._pilha = pilha.pop_all()
        return page

    def _gerar_token(self, page: Page) -> str:
        captcha = self._captcha
        try:
            token = page.evaluate(captcha.executar, captcha.espera_pelo_token * 1000)
        except self._erro_do_playwright as exc:
            raise TokenDoCaptchaError(
                captcha,
                f"{exc}. Quando ele mostra um desafio na janela do navegador por mais de "
                f"{captcha.espera_pelo_token:.0f} s, ou a janela é fechada, a coleta para: espere alguns minutos "
                "e tente de novo.",
            ) from exc
        if not isinstance(token, str) or not token:
            raise TokenDoCaptchaError(captcha, f"devolveu um token vazio: {token!r}.")
        return token
