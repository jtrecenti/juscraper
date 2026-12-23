"""Tokens do hCaptcha da busca do TSE, gerados no Chrome da máquina.

A busca exige um token do hCaptcha invisível do portal, de uso único. Num
Chrome aberto como processo comum (:mod:`juscraper.core.navegador`), com o
Playwright ligado a ele só por CDP, o hCaptcha entrega o token sem desafio,
em menos de 1 s; num navegador lançado pelo Playwright, ele pede um desafio
(22/12/2026). O token gerado na página vale também para o pedido feito por
``requests``, de modo que o navegador serve só para gerar os tokens.

O Playwright síncrono fica preso à thread que o abriu, e não roda dentro do
loop do Jupyter: o Chrome vive numa :class:`ThreadDedicada`, que só gera os
tokens. Os pedidos à API e a pasta de retomada ficam na thread de quem chama.
O Chrome só abre no primeiro token; o Ctrl-C o fecha e devolve o controle.
"""
from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from juscraper.core.exceptions import BotChallengeBlockedError, ExtraAusenteError, importando_extra
from juscraper.core.navegador import SessaoDoNavegador, abrir_navegador, encerrar_navegador, localizar_navegador
from juscraper.core.thread_interrompivel import ThreadDedicada

from .download import PORTAL

if TYPE_CHECKING:  # pragma: no cover - so o verificador de tipos le este bloco
    # Só para anotar: o Playwright é dependência opcional, importada em ``_Chrome._abrir``.
    from playwright.sync_api import Page

USO = "a busca de jurisprudência do TSE"
PAGINA_DA_BUSCA = f"{PORTAL}/#/jurisprudencia/pesquisa"

# Segundos para o portal abrir e montar o widget do hCaptcha (levou de 2 s a 12 s em 22/12/2026).
ESPERA_PELO_WIDGET = 60.0
# Segundos para o hCaptcha entregar um token. Sem desafio, leva menos de 3 s;
# com desafio, a promessa só se resolve se uma pessoa o resolver na janela.
ESPERA_PELO_TOKEN = 60.0

_WIDGET_PRONTO = "() => window.hcaptcha && document.querySelector('iframe[data-hcaptcha-widget-id]')"
_EXECUTAR_HCAPTCHA = """async (ms) => {
    const prazo = new Promise((_, falhar) => setTimeout(() => falhar(new Error("prazo esgotado")), ms));
    return (await Promise.race([window.hcaptcha.execute({async: true}), prazo])).response;
}"""


class TokenDoCaptchaError(RuntimeError):
    """O hCaptcha do TSE não entregou o token: pediu um desafio que ninguém resolveu, ou falhou."""


@contextmanager
def gerador_de_token(*, navegador: str | None = None) -> Iterator[Callable[[], str]]:
    """Dá a função que devolve um token novo do hCaptcha do TSE a cada chamada.

    O Chrome abre no primeiro token, e não na entrada do ``with``: a coleta que
    a retomada já completou não precisa dele. Fecha na saída.

    Args:
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.

    Raises:
        ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
        RuntimeError: Sem navegador instalado, ou o navegador não abriu.
        BotChallengeBlockedError: O Akamai do portal bloqueou o IP.
        TokenDoCaptchaError: O hCaptcha não entregou o token no prazo.
    """
    sessao = SessaoDoNavegador()
    chrome = _Chrome(navegador, sessao)
    with ThreadDedicada(nome="tse-hcaptcha", ao_interromper=sessao.cancelar_e_fechar, ao_fim=chrome.fechar) as thread:
        yield lambda: thread.rodar(chrome.token)


class _Chrome:
    """O portal da busca aberto no Chrome da máquina; tudo roda na thread dedicada."""

    def __init__(self, navegador: str | None, sessao: SessaoDoNavegador) -> None:
        self._navegador = navegador
        self._sessao = sessao
        self._pilha = ExitStack()
        self._gerar: Callable[[], str] | None = None

    def token(self) -> str:
        if self._gerar is None:
            self._gerar = self._abrir()
        return self._gerar()

    def fechar(self) -> None:
        self._pilha.close()

    def _abrir(self) -> Callable[[], str]:
        # Import tardio: o Playwright é dependência opcional, do extra ``navegador``.
        with importando_extra(ExtraAusenteError("playwright", "navegador", uso=USO)):
            from playwright import sync_api as playwright  # noqa: PLC0415 - extra [navegador]

        executavel = localizar_navegador(self._navegador, uso=USO, parametro='jus.scraper("tse", navegador=...)')
        # ``ignore_cleanup_errors``: no Windows, processos filhos do navegador podem
        # segurar arquivos do perfil por um instante.
        diretorio = self._pilha.enter_context(
            tempfile.TemporaryDirectory(prefix="juscraper-tse-", ignore_cleanup_errors=True)
        )
        processo, porta = abrir_navegador(executavel, Path(diretorio), self._sessao)
        self._pilha.callback(encerrar_navegador, processo)
        pw = self._pilha.enter_context(playwright.sync_playwright())
        context = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{porta}").contexts[0]
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(PAGINA_DA_BUSCA, wait_until="domcontentloaded", timeout=ESPERA_PELO_WIDGET * 1000)
        # O Akamai do portal bloqueia o IP com uma página "Access Denied", sem o widget.
        if page.title() == "Access Denied":
            raise BotChallengeBlockedError("TSE", PAGINA_DA_BUSCA)
        page.wait_for_function(_WIDGET_PRONTO, timeout=ESPERA_PELO_WIDGET * 1000)
        return lambda: _gerar_token(page, playwright.Error)


def _gerar_token(page: Page, erro_do_playwright: type[Exception]) -> str:
    try:
        token = page.evaluate(_EXECUTAR_HCAPTCHA, ESPERA_PELO_TOKEN * 1000)
    except erro_do_playwright as exc:
        raise TokenDoCaptchaError(
            f"O hCaptcha do TSE não entregou o token ({exc}). Quando ele mostra um desafio na janela do "
            f"navegador por mais de {ESPERA_PELO_TOKEN:.0f} s, ou a janela é fechada, a coleta para: espere "
            "alguns minutos e tente de novo."
        ) from exc
    if not isinstance(token, str) or not token:
        raise TokenDoCaptchaError(f"O hCaptcha do TSE devolveu um token vazio: {token!r}.")
    return token
