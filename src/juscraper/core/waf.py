"""Obtencao do cookie ``aws-waf-token`` de portais atras do AWS WAF.

O AWS WAF responde a requisicoes sem o cookie ``aws-waf-token`` com HTTP 202 e
um desafio JavaScript. O desafio so se resolve executando JavaScript, entao o
token sai de um Chromium controlado pelo Playwright (extra ``juscraper[navegador]``);
depois disso as requisicoes seguem em ``requests`` com o cookie.

O user agent precisa ser o de um Chrome comum: o WAF responde 403, antes mesmo de
oferecer o desafio, ao ``HeadlessChrome`` que o Playwright anuncia por padrao. A
sessao ``requests`` usa o mesmo :data:`USER_AGENT` do navegador que obteve o
token, porque o WAF amarra o cookie ao user agent.

Usado pelo STF (jurisprudencia) e pelo TJPE (consulta publica do PJe), que
renovam o cookie pelo mesmo caminho, :func:`requisitar_com_renovacao`. O TJTO so
detecta o desafio com :func:`eh_desafio_waf`.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any, NamedTuple

from juscraper.common.sob_demanda import requests
from juscraper.core.exceptions import (
    ExtraAusenteError,
    NavegadorIndisponivelError,
    WafChallengeError,
    importando_extra,
)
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

# O que o ``launch()`` do Playwright diz quando falta algo na maquina, o que falta e o comando que instala. As
# outras falhas dele (prazo, falta de memoria) podem passar na chamada seguinte.
_FALTA_NA_INSTALACAO = (
    ("Executable doesn't exist", "do Chromium do Playwright, que não está instalado", "playwright install chromium"),
    (
        "missing dependencies",
        "de bibliotecas do sistema que o Chromium usa e que não estão instaladas",
        "playwright install --with-deps chromium",
    ),
)

_CANCELADA = "A obtencao do cookie foi cancelada."


def eh_desafio_waf(resp: requests.Response) -> bool:
    """Diz se ``resp`` e o desafio JavaScript do AWS WAF, e nao a pagina pedida.

    Sem o cabecalho, so o 202 e examinado, no corpo inteiro.
    """
    if resp.headers.get("x-amzn-waf-action") == "challenge":
        return True
    if resp.status_code != 202:
        return False
    return any(marcador in resp.content for marcador in _MARCADORES_DESAFIO)


class _DesafioWAF(Exception):
    """Sinal interno do gancho de :func:`requisitar_com_renovacao`."""


class WafDoPortal(NamedTuple):
    """Como o raspador renova o cookie do WAF, e o tribunal que o erro de bloqueio cita.

    Attributes:
        renovar: Obtem o cookie ``aws-waf-token`` e o grava na sessao do raspador.
        tribunal: Sigla usada em :class:`WafChallengeError`.
    """

    renovar: Callable[[], None]
    tribunal: str


def requisitar_com_renovacao(
    enviar: Callable[..., requests.Response],
    method: str,
    url: str,
    waf: WafDoPortal,
    *,
    on_response: Callable[[requests.Response], None] | None = None,
    **kwargs: Any,
) -> requests.Response:
    """Faz a requisicao e, se o WAF desafiar, renova o cookie uma vez e a repete.

    O desafio e reconhecido no gancho ``on_response`` de
    :meth:`~juscraper.core.http.HTTPScraper._request_with_retry`, antes do
    ``expect_json`` e das novas tentativas da politica: o 202 de HTML nao vira
    corpo invalido repetido sem cookie novo. Repetir na mesma sessao preserva os
    outros cookies (no PJe, o ``JSESSIONID`` e os tokens ``ca`` da conversa Seam).

    Args:
        enviar: O ``_request_with_retry`` do raspador, chamado como
            ``enviar(method, url, on_response=..., **kwargs)``.
        method: Verbo HTTP.
        url: Endereco pedido, tambem citado em :class:`WafChallengeError`.
        waf: Como renovar o cookie e o tribunal do erro; ver :class:`WafDoPortal`.
        on_response: O gancho do proprio raspador, chamado depois da
            conferencia do desafio em cada resposta; sem ele, so o desafio e conferido.
        **kwargs: Repassados a ``enviar``.

    Returns:
        A resposta da primeira requisicao sem desafio.

    Raises:
        WafChallengeError: Quando o WAF desafia de novo logo depois da renovacao,
            ou quando ``renovar`` falha (cookie nao emitido, navegador que cai).
        ExtraAusenteError: Quando o Playwright nao esta instalado (extra ``juscraper[navegador]``).
        NavegadorIndisponivelError: Quando falta instalar o Chromium do Playwright.
        Exception: Outra falha de ``renovar`` que a matriz de falhas manda propagar
            (``ImportError`` inclusive), como veio.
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
        waf.renovar()
    except Exception as exc:
        # O extra ausente, a instalacao quebrada (``ImportError``) e o Chromium por
        # instalar nao sao bloqueio do portal: propagam, pela matriz de falhas.
        if falha_propaga(exc):
            raise
        # O cookie nao emitido ou o navegador que cai valem para a sessao inteira; por item, viraria
        # "nao encontrado" e relancaria o navegador.
        raise WafChallengeError(waf.tribunal, url, motivo=str(exc)) from exc
    try:
        return enviar(method, url, on_response=gancho, **kwargs)
    except _DesafioWAF:
        raise WafChallengeError(waf.tribunal, url) from None


def obter_waf_token(
    pagina: str,
    timeout: float = 60.0,
    *,
    tribunal: str,
    alternativa: str = "",
) -> str:
    """Abre ``pagina`` num Chromium headless e devolve o ``aws-waf-token``.

    Args:
        pagina: URL que o WAF protege; o desafio roda ao carrega-la.
        timeout: Segundos de espera pela pagina e pelo cookie. Default ``60``.
        tribunal: Nome usado nas mensagens de erro (ex.: ``"STF"``).
        alternativa: Frase acrescentada ao ``ExtraAusenteError`` e ao
            ``NavegadorIndisponivelError`` para indicar outro caminho sem Playwright (ex.: passar um cookie ja obtido).

    Returns:
        Valor do cookie ``aws-waf-token``.

    Raises:
        ExtraAusenteError: Quando o Playwright nao esta instalado (extra ``juscraper[navegador]``).
        NavegadorIndisponivelError: Quando falta instalar o Chromium do Playwright.
        RuntimeError: Quando o cookie nao aparece dentro de ``timeout``.

    No Ctrl-C, o controle volta na hora, mas o navegador so fecha ao fim do
    carregamento da pagina em que estiver (ate ``timeout``); num script, a saida
    do interpretador o fecha na hora.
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
        from playwright.sync_api import Error, sync_playwright  # noqa: PLC0415 - extra [navegador]

    with sync_playwright() as pw:
        # channel="chromium" usa o headless novo do Chromium, que resolve o desafio;
        # o chromium-headless-shell padrao do Playwright recebe 403.
        try:
            browser = pw.chromium.launch(headless=True, channel="chromium")
        except Error as exc:
            for trecho, falta, comando in _FALTA_NA_INSTALACAO:
                if trecho in str(exc):
                    mensagem = f"{tribunal}: a obtenção do cookie do AWS WAF precisa {falta}. Rode `{comando}`."
                    raise NavegadorIndisponivelError(f"{mensagem} {alternativa}".rstrip(), tribunal=tribunal) from exc
            raise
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
