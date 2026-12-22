"""Obtenção do cookie ``aws-waf-token`` de portais atrás do AWS WAF.

O WAF responde sem o cookie com HTTP 202 e um desafio JavaScript, que só um
navegador resolve: o token sai de um Chromium do Playwright (extra
``juscraper[navegador]``), e as requisições seguem em ``requests`` com o cookie
e o mesmo :data:`USER_AGENT`, porque o WAF amarra o cookie ao user agent (e
recusa com 403 o ``HeadlessChrome`` padrão do Playwright).
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import requests

from juscraper.core.exceptions import ExtraAusenteError, WafChallengeError, importando_extra
from juscraper.core.failures import falha_propaga
from juscraper.core.thread_interrompivel import rodar_em_thread_interrompivel

WAF_COOKIE = "aws-waf-token"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)

# Marcadores da pagina de desafio que o WAF serve no corpo do 202. O cabecalho
# ``x-amzn-waf-action`` e o sinal documentado; o corpo cobre a resposta que chega
# sem ele, como a que o TJPE devolveu no lugar do formulario da consulta publica.
_MARCADORES_DESAFIO = (b"gokuProps", b"awsWafCookieDomainList")

_CANCELADA = "A obtencao do cookie foi cancelada."


def eh_desafio_waf(resp: requests.Response) -> bool:
    """Diz se ``resp`` é o desafio JavaScript do AWS WAF, e não a página pedida.

    Sem o cabeçalho ``x-amzn-waf-action``, só o 202 é examinado, no corpo
    inteiro: um ``<head>`` longo empurraria as marcas para além de qualquer recorte.
    """
    if resp.headers.get("x-amzn-waf-action") == "challenge":
        return True
    if resp.status_code != 202:
        return False
    return any(marcador in resp.content for marcador in _MARCADORES_DESAFIO)


class _DesafioWAF(Exception):
    """Sinal interno do gancho de :func:`requisitar_com_renovacao`."""


def requisitar_com_renovacao(  # noqa: PLR0913 - espelha _request_with_retry, mais renovar e tribunal
    enviar: Callable[..., requests.Response],
    method: str,
    url: str,
    *,
    renovar: Callable[[], None],
    tribunal: str,
    on_response: Callable[[requests.Response], None] | None = None,
    **kwargs: Any,
) -> requests.Response:
    """Faz a requisição e, se o WAF desafiar, renova o cookie uma vez e a repete.

    O desafio é reconhecido no gancho ``on_response``, antes do ``expect_json``
    e das novas tentativas da política, para o 202 de HTML não virar corpo
    inválido repetido sem cookie novo. A repetição usa a mesma sessão e
    preserva os outros cookies.

    Args:
        enviar: O ``_request_with_retry`` do raspador, chamado como
            ``enviar(method, url, on_response=..., **kwargs)``.
        method: Verbo HTTP.
        url: Endereço pedido, também citado em :class:`WafChallengeError`.
        renovar: Obtém o cookie ``aws-waf-token`` e o grava na sessão do raspador.
        tribunal: Sigla usada em :class:`WafChallengeError`.
        on_response: Gancho do próprio raspador, chamado depois da conferência
            do desafio em cada resposta.
        **kwargs: Repassados a ``enviar``.

    Returns:
        A resposta da primeira requisição sem desafio.

    Raises:
        WafChallengeError: Quando o WAF desafia de novo depois da renovação, ou
            ``renovar`` falha.
        ExtraAusenteError: Quando o Playwright não está instalado.
        Exception: A falha de ``renovar`` que :func:`~juscraper.core.failures.falha_propaga`
            manda propagar (como ``ImportError``), como veio.
    """

    def gancho(resp: requests.Response) -> None:
        if eh_desafio_waf(resp):
            raise _DesafioWAF
        if on_response is not None:
            on_response(resp)

    try:
        return enviar(method, url, on_response=gancho, **kwargs)
    except _DesafioWAF:
        pass
    try:
        renovar()
    except Exception as exc:
        # O extra ausente e a instalacao quebrada (``ImportError``) nao sao
        # bloqueio do portal: propagam, pela matriz de falhas.
        if falha_propaga(exc):
            raise
        # Navegador ausente ou cookie nao emitido valem para a sessao inteira;
        # por item, viraria "nao encontrado" e relancaria o navegador.
        raise WafChallengeError(tribunal, url, motivo=str(exc)) from exc
    try:
        return enviar(method, url, on_response=gancho, **kwargs)
    except _DesafioWAF:
        raise WafChallengeError(tribunal, url) from None


def obter_waf_token(
    pagina: str,
    timeout: float = 60.0,
    *,
    tribunal: str,
    alternativa: str = "",
) -> str:
    """Abre ``pagina`` num Chromium headless e devolve o ``aws-waf-token``.

    No Ctrl-C, o controle volta na hora, mas o navegador só fecha ao fim do
    passo em que estiver (até ``timeout``); ver ``docs/_dev/extras-e-navegador.md``.

    Args:
        pagina: URL que o WAF protege; o desafio roda ao carregá-la.
        timeout: Segundos de espera pela página e pelo cookie.
        tribunal: Nome usado nas mensagens de erro (ex.: ``"STF"``).
        alternativa: Frase acrescentada ao ``ExtraAusenteError`` para indicar
            outro caminho sem Playwright (ex.: passar um cookie já obtido).

    Returns:
        Valor do cookie ``aws-waf-token``.

    Raises:
        ExtraAusenteError: Quando o Playwright não está instalado.
        RuntimeError: Quando o cookie não aparece dentro de ``timeout``, ou a obtenção é cancelada.
    """
    # O Playwright síncrono exige uma thread sem o loop ativo do Jupyter. No Ctrl-C, o
    # ``cancelar`` pede que o worker feche o navegador.
    cancelar = threading.Event()
    return rodar_em_thread_interrompivel(
        lambda: _obtain_waf_token(pagina, timeout, tribunal, alternativa, cancelar),
        nome="waf",
        ao_interromper=cancelar.set,
    )


def _obtain_waf_token(
    pagina: str, timeout: float, tribunal: str, alternativa: str, cancelar: threading.Event
) -> str:
    complemento = f"Depois, rode `playwright install chromium`. {alternativa}".rstrip()
    with importando_extra(ExtraAusenteError(
        "playwright", "navegador", uso=f"a obtenção do cookie {WAF_COOKIE}", tribunal=tribunal, complemento=complemento
    )):
        from playwright.sync_api import sync_playwright  # noqa: PLC0415 - extra [navegador]

    with sync_playwright() as pw:
        # channel="chromium" usa o headless novo do Chromium, que resolve o desafio;
        # o chromium-headless-shell padrao do Playwright recebe 403.
        browser = pw.chromium.launch(headless=True, channel="chromium")
        try:
            context = browser.new_context(user_agent=USER_AGENT, locale="pt-BR")
            page = context.new_page()
            # O Ctrl-C que chegou enquanto o navegador abria dispensa o carregamento.
            if cancelar.is_set():
                raise RuntimeError(_CANCELADA)
            page.goto(pagina, wait_until="domcontentloaded", timeout=timeout * 1000)
            prazo = time.monotonic() + timeout
            while not cancelar.is_set() and time.monotonic() < prazo:
                for cookie in context.cookies():
                    if cookie["name"] == WAF_COOKIE:
                        token: str = cookie["value"]
                        return token
                page.wait_for_timeout(500)
        finally:
            browser.close()
    # Cancelado na espera pelo cookie, o diagnostico de cookie nao emitido seria falso.
    if cancelar.is_set():
        raise RuntimeError(_CANCELADA)
    raise RuntimeError(
        f"O portal do {tribunal} nao emitiu o cookie {WAF_COOKIE} em {timeout:.0f}s. "
        "O desafio do WAF pode ter mudado ou exigido interacao."
    )
