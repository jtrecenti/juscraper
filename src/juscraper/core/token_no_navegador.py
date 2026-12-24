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

O raspador guarda o Chrome (:class:`TokenNoNavegadorMixin`): abre no primeiro
token, serve às chamadas seguintes e fecha com ``close()``, na saída do
``with``, na coleta do raspador ou no fim do processo. O Playwright síncrono
fica preso à thread que o abriu, e não roda dentro do loop do Jupyter: o
Chrome vive numa :class:`~.thread_interrompivel.ThreadDedicada`, que só gera
os tokens. Os pedidos ao portal e a pasta de retomada ficam na thread de quem
chama. O Ctrl-C fecha o Chrome e devolve o controle; o token seguinte abre outro.

Toda falha do Chrome que a matriz de falhas não manda propagar sai como
:class:`TokenDoCaptchaError`, um bloqueio anti-bot: sem token, nenhuma busca
seguinte passaria, e o lote encerra em vez de reabrir o navegador a cada item.
"""
from __future__ import annotations

import threading
import weakref
from collections import defaultdict
from collections.abc import Callable
from contextlib import ExitStack, suppress
from dataclasses import dataclass
from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Self

from .exceptions import BotChallengeBlockedError, ExtraAusenteError, importando_extra
from .failures import falha_vira_linha
from .intervalo import IntervaloEntrePedidos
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
        intervalo_entre_tokens: Segundos, no mínimo, entre dois tokens da
            fonte no processo, de qualquer instância; zero não espera.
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
    intervalo_entre_tokens: float = 0.0


# Tokens tentados numa busca que o portal recusa antes de desistir. Nas três fontes (o hCaptcha do TSE em
# 22/12/2026, o reCAPTCHA do TJMS e o Turnstile do TJGO em 23/12/2026), a recusa passou no token seguinte.
TOKENS_POR_RECUSA = 3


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


class ChromeDoCaptcha:
    """O Chrome da máquina com a página de um CAPTCHA, aberto no primeiro token e reaproveitado até :meth:`fechar`.

    Abrir o Chrome a cada coleta custa caro ao portal e ao IP: no TJGO, 14
    aberturas em 7 minutos deixaram o IP sem resposta do Projudi por uns 15
    minutos, e 55 termos seguidos num Chrome só passaram (23/12/2026). Por
    isso o raspador guarda um por CAPTCHA (:class:`TokenNoNavegadorMixin`).

    Cada Chrome aberto vive numa :class:`~.thread_interrompivel.ThreadDedicada`
    sua; os pedidos ao portal e a pasta de retomada ficam na thread de quem
    chama. A falha do token, o Ctrl-C e :meth:`fechar` (ou a saída do ``with``)
    fecham o Chrome e a thread, e o token seguinte abre outros; quando o Chrome
    que falhou já tinha dado um token, o mesmo pedido tenta uma vez num Chrome
    novo antes de levantar :class:`TokenDoCaptchaError`. Sem :meth:`fechar`, o Chrome fecha
    quando o objeto é coletado ou o processo termina, sem esperar por ele. A
    cópia (``pickle``, ``copy.deepcopy``) vai sem o Chrome e abre o seu.

    Args:
        captcha: A página e o JavaScript do CAPTCHA da fonte.
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.
    """

    # Por fonte e CAPTCHA, no processo: o portal vê o navegador e o IP, e as instâncias somam tokens.
    _intervalos_entre_tokens: ClassVar[defaultdict[tuple[str, str], IntervaloEntrePedidos]] = defaultdict(
        IntervaloEntrePedidos
    )

    def __init__(self, captcha: CaptchaNaPagina, *, navegador: str | None = None) -> None:
        """Prepara o Chrome, que só abre no primeiro :meth:`token`."""
        self._captcha = captcha
        self._navegador = navegador
        self._trava = threading.Lock()
        # O Chrome aberto, a thread dele e o finalizador que a encerra sem esperar; o finalizador não guarda
        # ``self``, e roda na falha do token, na coleta do objeto ou no fim do processo.
        self._aberto: tuple[_Chrome, ThreadDedicada, weakref.finalize[Any, Any]] | None = None

    def __getstate__(self) -> dict[str, Any]:
        """Só o CAPTCHA e o navegador: o Chrome, a thread e a trava não se copiam."""
        return {"captcha": self._captcha, "navegador": self._navegador}

    def __setstate__(self, estado: dict[str, Any]) -> None:
        """A cópia começa sem Chrome."""
        ChromeDoCaptcha.__init__(self, estado["captcha"], navegador=estado["navegador"])

    def token(self) -> str:
        """Um token novo, a :attr:`CaptchaNaPagina.intervalo_entre_tokens` ou mais do anterior.

        Raises:
            ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
            BotChallengeBlockedError: O bot manager do portal bloqueou o IP.
            TokenDoCaptchaError: O CAPTCHA não entregou o token no prazo, ou o
                navegador está ausente ou não abriu.
            BaseException: A interrupção (Ctrl-C) da espera, como veio.
        """
        captcha = self._captcha
        intervalo = self._intervalos_entre_tokens[captcha.fonte, captcha.captcha]
        with intervalo.pedido(captcha.intervalo_entre_tokens), self._trava:
            if self._aberto is not None:
                # O Chrome que ficou aberto pode ter morrido desde o token anterior (a janela fechada, o
                # computador suspenso): a falha dele abre outro, uma vez, antes de virar bloqueio.
                with suppress(TokenDoCaptchaError):
                    return self._token_de(self._aberto)
            return self._token_de(self._abrir())

    def _token_de(self, aberto: tuple[_Chrome, ThreadDedicada, weakref.finalize[Any, Any]]) -> str:
        chrome, thread, encerrar = aberto
        try:
            return thread.rodar(chrome.token)
        except BaseException:
            # O Chrome que falhou não dá o token seguinte, que abre outro, noutra thread. O fechamento fica na
            # fila da thread, sem espera: a falha dele não troca o erro que sobe, e o Ctrl-C volta já.
            self._aberto = None
            encerrar()
            raise

    def _abrir(self) -> tuple[_Chrome, ThreadDedicada, weakref.finalize[Any, Any]]:
        captcha = self._captcha
        chrome = _Chrome(captcha, self._navegador)
        nome = f"{captcha.fonte.lower()}-{captcha.captcha.lower()}"
        thread = ThreadDedicada(nome=nome, ao_interromper=chrome.interromper, ao_fim=chrome.fechar)
        self._aberto = (chrome, thread, weakref.finalize(self, thread.encerrar, esperar=False))
        return self._aberto

    def fechar(self) -> None:
        """Fecha o Chrome, esperando por ele; o :meth:`token` seguinte abre outro."""
        with self._trava:
            aberto, self._aberto = self._aberto, None
        if aberto is not None:
            _chrome, thread, encerrar = aberto
            encerrar.detach()
            thread.encerrar(esperar=True)

    def __enter__(self) -> Self:
        """Devolve o próprio Chrome, que fecha na saída do ``with``."""
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, erro: BaseException | None, rastro: TracebackType | None
    ) -> None:
        """Fecha o Chrome (:meth:`fechar`)."""
        self.fechar()


class TokenNoNavegadorMixin:
    """Raspador que gera tokens de CAPTCHA no Chrome da máquina, com :meth:`close` e ``with``.

    Guarda um :class:`ChromeDoCaptcha` por CAPTCHA, que fica aberto entre uma
    chamada e outra até :meth:`close`, a saída do ``with``, a coleta do
    raspador ou o fim do processo.

    Args:
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.
        *args: Repassados ao ``__init__`` seguinte.
        **kwargs: Repassados ao ``__init__`` seguinte.
    """

    def __init__(self, *args: Any, navegador: str | None = None, **kwargs: Any) -> None:
        """Guarda o executável; nenhum Chrome abre aqui."""
        super().__init__(*args, **kwargs)
        self.navegador = navegador
        self._chromes: dict[CaptchaNaPagina, ChromeDoCaptcha] = {}

    def _gerador_de_token(self, captcha: CaptchaNaPagina) -> Callable[[], str]:
        """A função que devolve um token novo de ``captcha`` a cada chamada, no Chrome do raspador."""
        # ``setdefault``: das threads que chegam juntas, vale o primeiro; o Chrome só abre no primeiro token.
        chrome = self._chromes.get(captcha) or self._chromes.setdefault(
            captcha, ChromeDoCaptcha(captcha, navegador=self.navegador)
        )
        return chrome.token

    def close(self) -> None:
        """Fecha o Chrome que o raspador abriu para os tokens; a chamada seguinte abre outro.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjgo = jus.scraper("tjgo")
            >>> df = tjgo.cjsg("dano moral", paginas=1)
            >>> tjgo.close()

            Ou, com o mesmo efeito na saída do bloco:

            >>> with jus.scraper("tjgo") as tjgo:
            ...     df = tjgo.cjsg("dano moral", paginas=1)
        """
        for chrome in list(self._chromes.values()):
            chrome.fechar()

    def __enter__(self) -> Self:
        """Devolve o próprio raspador."""
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, erro: BaseException | None, rastro: TracebackType | None
    ) -> None:
        """Fecha o Chrome (:meth:`close`)."""
        self.close()


class _Chrome:
    """A página do CAPTCHA aberta no Chrome da máquina; tudo roda na thread dedicada, menos :meth:`interromper`."""

    def __init__(self, captcha: CaptchaNaPagina, navegador: str | None) -> None:
        self._captcha = captcha
        self._navegador = navegador
        self._sessao = SessaoDoNavegador()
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

    def interromper(self) -> None:
        """Fecha o processo do Chrome sem esperar, da thread de quem chama: a chamada em curso falha."""
        self._sessao.cancelar_e_fechar()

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
