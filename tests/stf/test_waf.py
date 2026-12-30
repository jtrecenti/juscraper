"""Obtencao do cookie aws-waf-token com um Playwright falso (sem navegador nem rede).

A renovacao do STF (``STFScraper._renovar_token``) chama
:func:`juscraper.core.waf.obter_waf_token` com a pagina de busca do portal.
"""
import asyncio
import sys
import threading
import time
import types
from contextlib import contextmanager

import pytest
import responses

import juscraper as jus
from juscraper.core import waf
from juscraper.core.exceptions import NavegadorIndisponivelError
from juscraper.core.waf import USER_AGENT, WAF_COOKIE
from juscraper.courts.stf.client import PAGINA_BUSCA, STFScraper
from juscraper.courts.stf.download import BASE_URL
from juscraper.courts.stf.pecas import VISUALIZADOR_URL
from tests._ctrl_c import ctrl_c_na_espera
from tests._helpers import load_sample
from tests.stf._pecas import INCIDENTE, registrar_autos, registrar_desafio

#: A mensagem do Playwright 1.64 sem o Chromium dele, vista em 27/12/2026.
SEM_EXECUTAVEL = (
    "BrowserType.launch: Executable doesn't exist at /cache/ms-playwright/chromium-1248/chrome\n"
    "╔════════════════════════╗\n"
    "║ Looks like Playwright was just installed or updated. ║\n"
    "╚════════════════════════╝"
)

#: A mensagem começa por uma linha em branco e pela moldura.
SEM_BIBLIOTECAS = (
    "BrowserType.launch: \n"
    "╔════════════════════════╗\n"
    "║ Host system is missing dependencies to run browsers. ║\n"
    "╚════════════════════════╝"
)


class _Page:
    def __init__(self, context):
        self._context = context
        self.gotos: list[tuple[str, dict]] = []

    def goto(self, url, **kwargs):
        self.gotos.append((url, kwargs))

    def wait_for_timeout(self, _ms):
        self._context.esperas += 1


class _Context:
    def __init__(self, cookies_por_espera):
        self._cookies_por_espera = cookies_por_espera
        self.esperas = 0
        self.page = None

    def new_page(self):
        self.page = _Page(self)
        return self.page

    def cookies(self):
        return self._cookies_por_espera[min(self.esperas, len(self._cookies_por_espera) - 1)]


class _Browser:
    def __init__(self, context):
        self.context = context
        self.context_kwargs = None
        self.fechado = False

    def new_context(self, **kwargs):
        self.context_kwargs = kwargs
        return self.context

    def close(self):
        self.fechado = True


def _instalar_playwright_falso(mocker, cookies_por_espera):
    context = _Context(cookies_por_espera)
    browser = _Browser(context)
    launch = mocker.Mock(return_value=browser)

    @contextmanager
    def sync_playwright():
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        yield types.SimpleNamespace(chromium=types.SimpleNamespace(launch=launch))

    sync_api = types.ModuleType("playwright.sync_api")
    vars(sync_api)["sync_playwright"] = sync_playwright
    vars(sync_api)["Error"] = type("Error", (Exception,), {})
    mocker.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"), "playwright.sync_api": sync_api})
    return launch, browser


def _instalar_playwright_sem_navegador(mocker, mensagem=SEM_EXECUTAVEL):
    """O Playwright instalado, com o ``launch()`` que falha antes de abrir a página."""
    launch, _ = _instalar_playwright_falso(mocker, [[]])
    launch.side_effect = sys.modules["playwright.sync_api"].Error(mensagem)
    return launch


def _renovar(stf: STFScraper) -> str:
    stf._renovar_token()  # noqa: SLF001 - a renovacao do cookie, sem a busca que a dispara
    return stf.session.cookies[WAF_COOKIE]


def test_devolve_o_cookie_quando_o_desafio_termina(mocker):
    sem_cookie = [{"name": "AWSALB", "value": "x"}]
    com_cookie = [*sem_cookie, {"name": WAF_COOKIE, "value": "token-resolvido"}]
    launch, browser = _instalar_playwright_falso(mocker, [sem_cookie, sem_cookie, com_cookie])

    assert _renovar(jus.scraper("stf")) == "token-resolvido"

    launch.assert_called_once_with(headless=True, channel="chromium")
    assert browser.context_kwargs == {"user_agent": USER_AGENT, "locale": "pt-BR"}
    assert browser.context.page.gotos[0][0] == PAGINA_BUSCA
    assert browser.context.esperas == 2
    assert browser.fechado


def test_sem_cookie_ate_o_prazo_levanta_e_fecha_o_navegador(mocker):
    _, browser = _instalar_playwright_falso(mocker, [[]])
    stf = jus.scraper("stf")
    mocker.patch("juscraper.core.waf.time.monotonic", side_effect=[0.0, 0.0, 100.0])

    with pytest.raises(RuntimeError, match=WAF_COOKIE):
        _renovar(stf)

    assert browser.fechado


@pytest.mark.asyncio
@pytest.mark.parametrize("existing_token", [None, "token-expirado"])
async def test_acquisition_and_renewal_with_running_loop(mocker, existing_token):
    _, browser = _instalar_playwright_falso(mocker, [[{"name": WAF_COOKIE, "value": "token-novo"}]])
    stf = jus.scraper("stf", waf_token=existing_token)
    loop = asyncio.get_running_loop()
    with responses.RequestsMock() as mocked:
        mocked.add(responses.POST, BASE_URL, status=202, headers={"x-amzn-waf-action": "challenge"})
        mocked.add(
            responses.POST, BASE_URL,
            body=load_sample("stf", "listar_decisoes/no_results.json"), content_type="application/json",
        )
        n = stf.contar_decisoes("juscraper_probe_zero_hits_xyzqwe")
        assert mocked.calls[-1].request.headers["Cookie"] == "aws-waf-token=token-novo"
        assert len(mocked.calls) == 2
    assert n["acordaos"] == 0
    assert asyncio.get_running_loop() is loop
    assert browser.fechado


@pytest.mark.parametrize("operation", ["new_context", "goto"])
def test_browser_error_closes_browser_and_propagates(mocker, operation):
    _, browser = _instalar_playwright_falso(mocker, [[]])
    error = RuntimeError("Falha do navegador")
    target = browser if operation == "new_context" else _Page
    mocker.patch.object(target, operation, side_effect=error)

    with pytest.raises(RuntimeError, match="Falha do navegador") as caught:
        _renovar(jus.scraper("stf"))

    assert caught.value is error
    assert browser.fechado


@pytest.mark.parametrize(("mensagem", "comando"), [
    (SEM_EXECUTAVEL, "playwright install chromium"),
    (SEM_BIBLIOTECAS, "playwright install --with-deps chromium"),
], ids=["sem_executavel", "sem_bibliotecas"])
def test_navegador_por_instalar_diz_o_comando(mocker, mensagem, comando):
    launch = _instalar_playwright_sem_navegador(mocker, mensagem)

    with pytest.raises(NavegadorIndisponivelError) as erro:
        _renovar(jus.scraper("stf"))

    assert str(erro.value).startswith("STF: ")
    assert str(erro.value).endswith(
        f"Rode `{comando}`. Ou passe um cookie ja obtido em `jus.scraper('stf', waf_token=...)`."
    )
    assert erro.value.__cause__ is launch.side_effect


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_navegador_que_cai_no_meio_do_lote_guarda_o_que_ja_veio(mocker):
    """A falha que pode passar depois (memória, prazo) encerra o lote, sem descartar as linhas anteriores."""
    _instalar_playwright_sem_navegador(mocker, "BrowserType.launch: Failed to launch the browser process.")
    registrar_autos()
    registrar_desafio(VISUALIZADOR_URL)

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = jus.scraper("stf").listar_pecas([INCIDENTE, "123"])

    assert df["motivo_falha"].notna().tolist() == [False] * 11 + [True]


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_sem_o_chromium_do_playwright_a_lista_de_pecas_nao_diz_bloqueio(mocker):
    """Antes, a linha saía com ``motivo_falha="bloqueio_anti_bot"``, como se o portal tivesse bloqueado."""
    _instalar_playwright_sem_navegador(mocker)
    registrar_desafio(VISUALIZADOR_URL)

    with pytest.raises(NavegadorIndisponivelError, match="playwright install chromium"):
        jus.scraper("stf").listar_pecas(["2224694", "123"])

    assert len(responses.calls) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="signal.pthread_kill nao existe no Windows")
@pytest.mark.usefixtures("ctrl_c_ativo")
def test_ctrl_c_com_navegador_preso_devolve_o_controle_e_fecha_o_navegador(mocker):
    """O Ctrl-C volta na hora, sem esperar o ``goto`` preso, e o worker fecha o navegador depois.

    O sinal so sai com o ``goto`` falso preso e a thread principal esperando o
    worker (conferido na pilha, nao por prazo fixo, que sob carga chegaria cedo
    demais), e vai a outra thread, como o SIGINT do terminal pode ir no macOS.
    """
    _, browser = _instalar_playwright_falso(mocker, [[]])
    preso, liberar, fechou = threading.Event(), threading.Event(), threading.Event()
    fechar = browser.close
    worker_daemon: list[bool] = []

    def goto_preso(_page, _url, **_kwargs):
        worker_daemon.append(threading.current_thread().daemon)
        preso.set()
        liberar.wait(10)

    def fechar_e_avisar():
        fechar()
        fechou.set()

    mocker.patch.object(_Page, "goto", goto_preso)
    mocker.patch.object(browser, "close", fechar_e_avisar)

    inicio = time.monotonic()
    with ctrl_c_na_espera(preso, waf.obter_waf_token) as falha_do_envio:
        try:
            # ``timeout`` curto: sem o cancelamento, o worker ainda esperaria o cookie depois do ``goto``.
            with pytest.raises(KeyboardInterrupt):
                waf.obter_waf_token(PAGINA_BUSCA, 1, tribunal="STF")
            decorrido = time.monotonic() - inicio
        finally:
            liberar.set()

    assert not falha_do_envio, falha_do_envio
    assert decorrido < 5
    assert worker_daemon == [True]
    # O bloco so termina com o worker encerrado, conferido pela lista de threads.
    assert fechou.is_set()
    # Cancelado, o worker nao espera o cookie depois do ``goto``.
    assert browser.context.esperas == 0


def test_cancelado_enquanto_o_navegador_abre_nao_carrega_a_pagina(mocker):
    _, browser = _instalar_playwright_falso(mocker, [[]])
    cancelar = threading.Event()
    cancelar.set()

    with pytest.raises(RuntimeError, match="cancelada"):
        waf._obtain_waf_token(PAGINA_BUSCA, 60, "STF", "", cancelar)  # noqa: SLF001 - o worker, sem o chamador

    assert browser.context.page.gotos == []
    assert browser.fechado


def test_cancelado_na_espera_pelo_cookie_diz_que_foi_cancelado(mocker):
    """O cancelamento no meio da espera pelo cookie nao vira "cookie nao emitido"."""
    _, browser = _instalar_playwright_falso(mocker, [[]])
    cancelar = threading.Event()
    mocker.patch.object(_Page, "wait_for_timeout", side_effect=lambda _ms: cancelar.set())

    with pytest.raises(RuntimeError, match="cancelada"):
        waf._obtain_waf_token(PAGINA_BUSCA, 60, "STF", "", cancelar)  # noqa: SLF001 - o worker, sem o chamador

    assert len(browser.context.page.gotos) == 1
    assert browser.fechado
