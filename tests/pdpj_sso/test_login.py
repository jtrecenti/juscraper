"""Login gov.br com um Playwright falso (sem navegador nem rede)."""
import asyncio
import os
import re
import subprocess
import sys
import threading
import time
import types
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import pytest

from juscraper.aggregators._pdpj_sso import login
from juscraper.aggregators._pdpj_sso.credencial import CredencialPdpj
from juscraper.aggregators._pdpj_sso.login import (
    PORTAL_CONSULTA,
    _aguardar,
    _Captura,
    _corpo_json,
    _esperar_credencial,
    _timeout_de_navegacao,
    obter_credencial_govbr,
)
from juscraper.aggregators._pdpj_sso.offline import URL_COOKIES_SSO
from juscraper.core import navegador
from juscraper.core.exceptions import ExtraAusenteError
from juscraper.core.navegador import SessaoDoNavegador
from tests._ctrl_c import ctrl_c_na_espera
from tests._helpers import ProcessoDoNavegadorFalso
from tests.pdpj_sso._jwt import token

_SSO = "https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect/auth?client_id=x"
_TOKEN = "https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect/token"
_API = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/?numeroProcesso=1"
# O login so aceita bearer que seja JWT; os nomes ficam no claim ``sub``.
_DO_PORTAL = token(sub="do-portal")
_DE_FORA = token(sub="de-fora")
_APOS_RELOAD = token(sub="apos-reload")


def _requisicao(url, bearer=None):
    headers = {} if bearer is None else {"authorization": f"Bearer {bearer}"}
    return "request", types.SimpleNamespace(url=url, headers=headers)


def _resposta_token(dados, *, ok=True, url=_TOKEN, metodo="POST"):
    return "response", types.SimpleNamespace(
        url=url, ok=ok, request=types.SimpleNamespace(method=metodo), json=lambda: dados,
    )


class _ErroFalso(Exception):
    """Faz o papel de ``playwright.sync_api.Error``."""


class _TimeoutFalso(_ErroFalso):
    """Faz o papel de ``playwright.sync_api.TimeoutError``, subclasse do ``Error``.

    Nao e o ``TimeoutError`` nativo: se o codigo tolerasse o nativo no lugar do
    do Playwright, os testes de portal lento ficariam vermelhos.
    """


class _Page:
    """Pagina cujo estado avanca um passo a cada ``wait_for_timeout``.

    ``urls[i]`` e a URL no passo ``i`` (a ultima se repete); ``eventos[i]`` sao
    disparados nas escutas do contexto ao entrar no passo ``i``, e
    ``eventos["goto"]`` quando o codigo recarrega a pagina.
    """

    def __init__(self, context, urls, eventos, fecha_no_passo):
        self._context = context
        self._urls = urls
        self._eventos = eventos
        self._fecha_no_passo = fecha_no_passo
        self.passo = 0
        self.gotos: list[str] = []
        self.goto_kwargs: list[dict] = []
        self.esperas_ms: list = []

    @property
    def url(self):
        return self._urls[min(self.passo, len(self._urls) - 1)]

    def is_closed(self):
        return self._fecha_no_passo is not None and self.passo >= self._fecha_no_passo

    def goto(self, url, **kwargs):
        self.gotos.append(url)
        self.goto_kwargs.append(kwargs)
        if len(self.gotos) > 1:
            self._context.disparar(self._eventos.get("goto", []))

    def wait_for_timeout(self, ms):
        self.esperas_ms.append(ms)
        self.passo += 1
        self._context.disparar(self._eventos.get(self.passo, []))


class _Context:
    def __init__(self, urls, eventos, fecha_no_passo):
        self.handlers: dict[str, list] = {}
        self.page = _Page(self, urls, eventos, fecha_no_passo)
        self.pages = [self.page]
        self.abas_novas = 0
        # Cada leitura dos cookies: a URL pedida e se o navegador ja estava encerrado.
        self.leituras_de_cookies: list[tuple[str, bool]] = []
        self.cookies_do_navegador: list[dict] | Exception = []
        self.processo = ProcessoDoNavegadorFalso()

    def cookies(self, url):
        self.leituras_de_cookies.append((url, self.processo.encerrado))
        if isinstance(self.cookies_do_navegador, Exception):
            raise self.cookies_do_navegador
        return self.cookies_do_navegador

    def on(self, evento, handler):
        self.handlers.setdefault(evento, []).append(handler)

    def new_page(self):
        self.abas_novas += 1
        return self.page

    def disparar(self, eventos):
        for nome, objeto in eventos:
            for handler in self.handlers.get(nome, []):
                handler(objeto)


class _Browser:
    def __init__(self, context, processo):
        self.context = context
        self.contexts = [context]
        self.processo = processo


def _instalar_playwright_falso(mocker, urls, eventos, fecha_no_passo=None):
    """Substitui o Playwright e a abertura do navegador.

    Devolve o mock do ``connect_over_cdp`` e o browser falso; ``browser.processo``
    e o processo falso do navegador, para conferir que ele foi encerrado.
    """
    contexto = _Context(urls, eventos, fecha_no_passo)
    browser = _Browser(contexto, contexto.processo)
    launch = mocker.Mock(return_value=browser)
    mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
    mocker.patch.object(navegador, "abrir_navegador", return_value=(browser.processo, 9222))

    @contextmanager
    def sync_playwright():
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        yield types.SimpleNamespace(chromium=types.SimpleNamespace(connect_over_cdp=launch))

    sync_api = types.ModuleType("playwright.sync_api")
    vars(sync_api)["sync_playwright"] = sync_playwright
    vars(sync_api)["Error"] = _ErroFalso
    vars(sync_api)["TimeoutError"] = _TimeoutFalso
    mocker.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"), "playwright.sync_api": sync_api})
    return launch, browser


@pytest.fixture(autouse=True)
def _sem_esperas(monkeypatch):
    monkeypatch.setattr(login, "ESPERA_ANTES_DO_RELOAD", 0.0)
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 0.0)


def test_resposta_do_endpoint_de_token_da_access_e_refresh(mocker):
    launch, browser = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {2: [_resposta_token({"access_token": "acesso", "refresh_token": "renovacao"})]},
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj("acesso", "renovacao")

    launch.assert_called_once_with("http://127.0.0.1:9222")
    assert browser.context.page.gotos == [PORTAL_CONSULTA]
    assert browser.processo.encerrado


def test_so_o_cabecalho_da_access_sem_refresh_e_ignora_host_de_fora(mocker):
    _, browser = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [_requisicao("https://www.gov.br/api", _DE_FORA)],
            2: [_requisicao(_API, _DO_PORTAL)],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)
    assert browser.processo.encerrado


def test_corpo_de_token_descartado_pelo_navegador_nao_derruba_o_login(mocker):
    """O ``Error`` do Playwright na leitura do corpo é ignorado, e a resposta seguinte vale."""

    def corpo_descartado():
        raise _ErroFalso("Response body is unavailable")

    descartada = "response", types.SimpleNamespace(
        url=_TOKEN, ok=True, request=types.SimpleNamespace(method="POST"), json=corpo_descartado,
    )
    _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [descartada],
            2: [_resposta_token({"access_token": "acesso", "refresh_token": "renovacao"})],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj("acesso", "renovacao")


def test_resposta_de_token_com_erro_e_ignorada(mocker):
    _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [_resposta_token({"access_token": "nao-deveria"}, ok=False)],
            2: [_requisicao(_API, _DO_PORTAL)],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


def test_volta_ao_portal_sem_token_recarrega_a_consulta_uma_vez(mocker):
    _, browser = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {"goto": [_requisicao(_API, _APOS_RELOAD)]},
    )

    # Prazo curto: se o reload regredir, o teste falha em segundos em vez de esperar 300 s.
    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert browser.context.page.gotos == [PORTAL_CONSULTA, PORTAL_CONSULTA]


def test_portal_sem_token_nao_repete_reload_ate_o_prazo(mocker, monkeypatch):
    monkeypatch.setattr(login, "ESPERA_ANTES_DO_RELOAD", 2.0)
    _, navegador = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {},
    )
    pagina = navegador.context.page
    # O relógio acompanha os passos de 500 ms, sem depender de quantas vezes é consultado.
    monkeypatch.setattr(login, "time", types.SimpleNamespace(monotonic=lambda: pagina.passo * 0.5))
    navegar = mocker.spy(login, "_navegar")

    with pytest.raises(RuntimeError, match="nao terminou em 12s"):
        obter_credencial_govbr(timeout=12)

    assert pagina.passo == 24
    # Uma abertura inicial e um único reload, mesmo após várias janelas de espera.
    assert navegar.call_count == 2
    assert pagina.gotos == [PORTAL_CONSULTA, PORTAL_CONSULTA]
    assert navegador.processo.encerrado


def test_sem_token_ate_o_prazo_levanta_e_fecha_o_navegador(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {})
    mocker.patch("juscraper.aggregators._pdpj_sso.login.time.monotonic", side_effect=[0.0, 0.0, 0.0, 0.0, 500.0])

    with pytest.raises(RuntimeError, match="auth\\(token\\)"):
        obter_credencial_govbr(timeout=300)

    assert browser.processo.encerrado


def test_janela_fechada_levanta(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA, _SSO], {}, fecha_no_passo=2)

    with pytest.raises(RuntimeError, match="fechada"):
        obter_credencial_govbr(timeout=5)

    assert browser.processo.encerrado


def test_sem_playwright_orienta_a_instalar_o_extra(extra_ausente):
    extra_ausente("playwright.sync_api")

    with pytest.raises(ExtraAusenteError) as erro:
        obter_credencial_govbr()

    assert str(erro.value) == (
        "O login pelo gov.br precisa do pacote opcional `playwright`. "
        "Instale o extra que o traz: `pip install 'juscraper[navegador]'`. "
        "Ou passe um token já obtido em `auth(token)` ou na variável PDPJ_JWT."
    )
    assert erro.value.tribunal is None


def test_bearer_que_nao_e_jwt_e_ignorado(mocker):
    _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {1: [_requisicao(_API, "undefined")], 2: [_requisicao(_API, _DO_PORTAL)]},
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


def test_com_bearer_espera_a_resposta_de_token_para_ter_o_refresh(mocker, monkeypatch):
    # Espera real maior que os passos do falso: a resposta de token chega dois
    # passos depois do cabecalho e ainda dentro da janela de espera.
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 30.0)
    _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            2: [_requisicao(_API, _DO_PORTAL)],
            4: [_resposta_token({"access_token": _DO_PORTAL, "refresh_token": "renovacao"})],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, "renovacao")


def test_so_access_token_retorna_apos_espera_pelo_refresh_antes_do_prazo(mocker, monkeypatch):
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 2.25)
    _, navegador = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {2: [_requisicao(_API, _DO_PORTAL)]},
    )
    pagina = navegador.context.page
    monkeypatch.setattr(login, "time", types.SimpleNamespace(monotonic=lambda: pagina.passo * 0.5))

    assert obter_credencial_govbr(timeout=12) == CredencialPdpj(_DO_PORTAL, None)

    # O token chega em 1 s; a primeira volta após os 2,25 s de espera ocorre em 3,5 s.
    assert pagina.passo * 0.5 == 3.5
    assert pagina.gotos == [PORTAL_CONSULTA]
    assert navegador.processo.encerrado


def test_reload_lento_nao_interrompe_a_espera(mocker):
    _, browser = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_requisicao(_API, _APOS_RELOAD)]},
    )
    goto_original = _Page.goto

    def goto(self, url, **kwargs):
        goto_original(self, url, **kwargs)
        if len(self.gotos) > 1:
            raise _TimeoutFalso("Timeout 30000ms exceeded")

    mocker.patch.object(_Page, "goto", goto)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert browser.processo.encerrado


def test_cancelamento_encerra_a_espera(mocker):
    _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {})
    cancelar = threading.Event()
    cancelar.set()
    page = types.SimpleNamespace(is_closed=lambda: False)

    with pytest.raises(RuntimeError, match="cancelado"):
        _esperar_credencial(page, _Captura(), 5, cancelar, _ErroFalso)  # type: ignore[arg-type]  # dublê da Page


@pytest.mark.usefixtures("ctrl_c_ativo")
@pytest.mark.skipif(sys.platform == "win32", reason="signal.pthread_kill nao existe no Windows")
def test_ctrl_c_chega_ao_chamador_sem_esperar_o_worker(mocker):
    preso, cancelado = threading.Event(), threading.Event()

    def worker(_timeout, _navegador, sessao, _cookies_do_sso):
        preso.set()
        sessao.cancelar.wait(10)
        cancelado.set()
        raise RuntimeError("Login no gov.br cancelado.")

    mocker.patch.object(login, "_obter_credencial", side_effect=worker)
    inicio = time.monotonic()

    with ctrl_c_na_espera(preso, login.obter_credencial_govbr) as falha_do_envio:
        with pytest.raises(KeyboardInterrupt):
            obter_credencial_govbr(timeout=5)
        decorrido = time.monotonic() - inicio

    assert not falha_do_envio, falha_do_envio
    assert decorrido < 5
    assert cancelado.is_set()


def test_ctrl_c_logo_depois_de_iniciar_o_worker_cancela_o_login(mocker):
    """Ctrl-C entre o ``start`` do worker e o ``join`` tambem cancela o login.

    O ``KeyboardInterrupt`` chega quando o worker ja esta rodando; sem o
    cancelamento, o navegador ficaria aberto ate o prazo do login.
    """
    cancelado = threading.Event()

    def worker(_timeout, _navegador, sessao, _cookies_do_sso):
        sessao.cancelar.wait(10)
        cancelado.set()
        raise RuntimeError("Login no gov.br cancelado.")

    mocker.patch.object(login, "_obter_credencial", side_effect=worker)
    start_original = threading.Thread.start

    def start(self):
        start_original(self)
        raise KeyboardInterrupt

    mocker.patch.object(threading.Thread, "start", start)

    with pytest.raises(KeyboardInterrupt):
        obter_credencial_govbr(timeout=5)

    assert cancelado.wait(5)


@pytest.mark.usefixtures("ctrl_c_ativo")
@pytest.mark.skipif(sys.platform == "win32", reason="signal.pthread_kill nao existe no Windows")
def test_ctrl_c_nao_espera_worker_preso(mocker):
    """Worker preso num passo que nao confere o cancelamento (``goto`` longo, por exemplo)."""
    preso, liberar = threading.Event(), threading.Event()

    def worker(*_args):
        preso.set()
        liberar.wait(10)

    mocker.patch.object(login, "_obter_credencial", side_effect=worker)
    inicio = time.monotonic()

    with ctrl_c_na_espera(preso, login.obter_credencial_govbr) as falha_do_envio:
        try:
            with pytest.raises(KeyboardInterrupt):
                obter_credencial_govbr(timeout=5)
            decorrido = time.monotonic() - inicio
        finally:
            liberar.set()

    assert not falha_do_envio, falha_do_envio
    assert decorrido < 5


def test_timeout_de_navegacao_tem_teto_e_respeita_o_prazo():
    assert _timeout_de_navegacao(prazo=1000.0, agora=0.0) == login.TIMEOUT_NAVEGACAO * 1000
    assert _timeout_de_navegacao(prazo=10.0, agora=5.0) == 5000
    assert _timeout_de_navegacao(prazo=10.0, agora=9.9) == 1000


def test_toda_navegacao_do_portal_respeita_o_teto(mocker):
    """Abertura e reload: nenhum ``goto`` espera o prazo inteiro do login."""
    _, browser = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {"goto": [_requisicao(_API, _APOS_RELOAD)]},
    )

    obter_credencial_govbr(timeout=300)

    timeouts = [kwargs["timeout"] for kwargs in browser.context.page.goto_kwargs]
    assert len(timeouts) == 2
    assert all(t <= login.TIMEOUT_NAVEGACAO * 1000 for t in timeouts)
    # Com prazo folgado, a abertura usa o teto inteiro.
    assert timeouts[0] == login.TIMEOUT_NAVEGACAO * 1000
    # Sem esperar imagens e scripts de terceiros: o token aparece antes do ``load``.
    assert [kwargs["wait_until"] for kwargs in browser.context.page.goto_kwargs] == ["domcontentloaded"] * 2


def test_abertura_lenta_do_portal_nao_interrompe_a_espera(mocker):
    _instalar_playwright_falso(mocker, [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA], {2: [_requisicao(_API, _DO_PORTAL)]})
    goto_original = _Page.goto

    def goto(self, url, **kwargs):
        goto_original(self, url, **kwargs)
        raise _TimeoutFalso("Timeout 30000ms exceeded")

    mocker.patch.object(_Page, "goto", goto)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT enviado ao proprio processo")
def test_ctrl_c_com_worker_preso_nao_segura_a_saida_do_interpretador():
    """O worker e daemon: o processo sai logo depois do Ctrl-C, sem esperar o ``goto`` preso."""
    # O cronômetro fica no filho e cobre só do Ctrl-C até a saída do
    # interpretador. Medido do pai, o intervalo incluiria a partida do Python e
    # o import do juscraper, que sob carga passam do limite sozinhos. O
    # ``atexit`` serve de marca de saída porque o interpretador só o executa
    # depois de esperar as threads que não são daemon. O Ctrl-C sai pelo mesmo
    # ``ctrl_c_na_espera`` dos outros testes (o filho o acha pelo
    # ``PYTHONPATH`` na raiz do repositório), que dispara o cronômetro logo
    # antes do sinal. O Ctrl-C sai do bloco, que então não espera o worker
    # preso de propósito. Até o Python 3.12, o
    # Ctrl-C que interrompe o ``join`` faz o ``threading`` liberar o lock do
    # worker vivo e dá-lo por encerrado (tratamento do bpo-45274). O
    # interpretador então sai sem esperar o worker, com ou sem daemon, e o
    # tempo não denuncia um worker não daemon. Por isso o worker falso também
    # informa se a própria thread é daemon, o que vale em toda versão. O filho
    # reinstala o tratamento do Ctrl-C, pelo mesmo motivo da fixture
    # ctrl_c_ativo (tests/conftest.py): ele herda o SIGINT do pytest.
    codigo = (
        "import atexit, signal, sys, threading, time\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "from juscraper.aggregators._pdpj_sso import login\n"
        "worker_preso = threading.Event()\n"
        "def credencial_presa(*_a):\n"
        "    print(f'worker_daemon={threading.current_thread().daemon}', file=sys.stderr)\n"
        "    worker_preso.set()\n"
        "    time.sleep(20)\n"
        "from tests._ctrl_c import ctrl_c_na_espera\n"
        "login._obter_credencial = credencial_presa\n"
        "def marcar_inicio():\n"
        "    inicio = time.monotonic()\n"
        "    atexit.register(lambda: print(f'saida_em={time.monotonic() - inicio:.3f}', file=sys.stderr))\n"
        "with ctrl_c_na_espera(worker_preso, login.obter_credencial_govbr, ao_enviar=marcar_inicio) as falhas:\n"
        "    try:\n"
        "        login.obter_credencial_govbr(timeout=5)\n"
        "    finally:\n"
        "        print(f'falhas_do_envio={falhas}', file=sys.stderr)\n"
    )
    completado = subprocess.run(
        [sys.executable, "-c", codigo], capture_output=True, encoding="utf-8", timeout=120, check=False,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])},
    )

    assert "falhas_do_envio=[]" in completado.stderr, completado.stderr
    assert "KeyboardInterrupt" in completado.stderr
    assert "worker_daemon=True" in completado.stderr, completado.stderr
    saida = re.search(r"saida_em=([\d.]+)", completado.stderr)
    assert saida is not None, completado.stderr
    assert float(saida.group(1)) < 5


def test_erro_de_rede_na_abertura_sobe_na_hora(mocker):
    _instalar_playwright_falso(mocker, ["chrome-error://chromewebdata/"], {})
    erro_de_rede = _ErroFalso("net::ERR_NAME_NOT_RESOLVED at https://portaldeservicos")
    mocker.patch.object(_Page, "goto", side_effect=erro_de_rede)
    inicio = time.monotonic()

    with pytest.raises(_ErroFalso, match="ERR_NAME_NOT_RESOLVED"):
        obter_credencial_govbr(timeout=5)

    assert time.monotonic() - inicio < 2


def test_janela_fechada_durante_a_navegacao_diz_que_fechou(mocker):
    _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {}, fecha_no_passo=0)
    mocker.patch.object(_Page, "goto", side_effect=_ErroFalso("Target page, context or browser has been closed"))

    with pytest.raises(RuntimeError, match="fechada"):
        obter_credencial_govbr(timeout=5)


def test_reload_interrompido_por_outra_navegacao_nao_derruba_o_login(mocker):
    """Um clique do usuario antes do commit aborta o reload; o token chega pela navegacao dele."""
    _, browser = _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_requisicao(_API, _APOS_RELOAD)]},
    )
    goto_original = _Page.goto

    def goto(self, url, **kwargs):
        goto_original(self, url, **kwargs)
        if len(self.gotos) > 1:
            raise _ErroFalso(f'Navigation to "{url}" is interrupted by another navigation')

    mocker.patch.object(_Page, "goto", goto)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert browser.processo.encerrado


def test_erro_fora_do_playwright_no_reload_sobe(mocker):
    """Bug no codigo nao e navegacao interrompida: so o ``Error`` do Playwright e tolerado no reload."""
    _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_requisicao(_API, _APOS_RELOAD)]},
    )
    goto_original = _Page.goto

    def goto(self, url, **kwargs):
        goto_original(self, url, **kwargs)
        if len(self.gotos) > 1:
            raise AttributeError("bug no reload")

    mocker.patch.object(_Page, "goto", goto)

    with pytest.raises(AttributeError, match="bug no reload"):
        obter_credencial_govbr(timeout=5)


def test_log_do_reload_tolerado_nao_registra_a_mensagem(mocker, caplog):
    """A mensagem do Playwright traz a URL de destino, que pode levar o ``code`` do SSO."""
    _instalar_playwright_falso(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_requisicao(_API, _APOS_RELOAD)]},
    )
    goto_original = _Page.goto

    def goto(self, url, **kwargs):
        goto_original(self, url, **kwargs)
        if len(self.gotos) > 1:
            destino = "https://portaldeservicos.pdpj.jus.br/home#code=segredo"
            raise _ErroFalso(f'interrupted by another navigation to "{destino}"')

    mocker.patch.object(_Page, "goto", goto)
    caplog.set_level("DEBUG", logger=login.logger.name)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert "_ErroFalso" in caplog.text
    assert "segredo" not in caplog.text


def test_captura_guarda_o_primeiro_bearer_e_ignora_cabecalho_que_nao_e_bearer():
    captura = _Captura()
    primeiro, segundo = token(sub="primeiro"), token(sub="segundo")
    basic = types.SimpleNamespace(url=_API, headers={"authorization": "Basic abc"})

    captura.ao_requisitar(basic)  # type: ignore[arg-type]  # dublê do Request
    assert captura.bearer is None
    captura.ao_requisitar(_requisicao(_API, primeiro)[1])
    captura.ao_requisitar(_requisicao(_API, segundo)[1])

    assert captura.bearer == primeiro


def test_resposta_de_token_sem_refresh_vence_o_bearer():
    captura = _Captura()
    acesso = token(sub="do-sso")
    captura.ao_requisitar(_requisicao(_API, token(sub="do-portal"))[1])
    captura.ao_responder(_resposta_token({"access_token": acesso})[1])

    captura.processar()

    assert captura.resultado() == CredencialPdpj(acesso)


class _ErroDeLeitura(Exception):
    """Faz o papel do ``Error`` do Playwright na leitura do corpo."""


def _resposta_que_levanta(erro):
    def json():
        raise erro

    return types.SimpleNamespace(ok=True, json=json)


@pytest.mark.parametrize("erro", [ValueError("nao e JSON"), _ErroDeLeitura("corpo descartado")])
def test_corpo_ilegivel_vira_dicionario_vazio(erro):
    assert _corpo_json(cast(Any, _resposta_que_levanta(erro)), (ValueError, _ErroDeLeitura)) == {}


def test_erro_fora_dos_de_leitura_sobe():
    with pytest.raises(KeyError):
        _corpo_json(cast(Any, _resposta_que_levanta(KeyError("bug"))), (ValueError, _ErroDeLeitura))


def test_corpo_que_nao_e_objeto_vira_dicionario_vazio():
    resposta = types.SimpleNamespace(ok=True, json=lambda: ["lista"])
    assert _corpo_json(cast(Any, resposta), (ValueError,)) == {}


def _page_que_falha_na_espera(*, fechada):
    def wait_for_timeout(_ms):
        raise _ErroFalso("Target closed")

    return types.SimpleNamespace(wait_for_timeout=wait_for_timeout, is_closed=lambda: fechada)


def test_espera_interrompida_com_janela_fechada_diz_que_fechou():
    with pytest.raises(RuntimeError, match="janela"):
        _aguardar(cast(Any, _page_que_falha_na_espera(fechada=True)))


def test_espera_interrompida_com_janela_aberta_sobe_o_erro():
    with pytest.raises(_ErroFalso, match="Target closed"):
        _aguardar(cast(Any, _page_que_falha_na_espera(fechada=False)))


def test_login_abre_o_navegador_informado_num_perfil_temporario(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {1: [_requisicao(_API, _DO_PORTAL)]})

    assert obter_credencial_govbr(timeout=5, navegador="/opt/edge/msedge") == CredencialPdpj(_DO_PORTAL, None)

    cast(Any, login.localizar_navegador).assert_called_once_with(
        "/opt/edge/msedge", uso="o login pelo gov.br", parametro="auth_govbr(navegador=...)"
    )
    (executavel, perfil, sessao), _ = cast(Any, navegador.abrir_navegador).call_args
    assert executavel == "/usr/bin/google-chrome"
    assert isinstance(perfil, Path)
    assert not perfil.exists()  # o perfil temporario e apagado no fim
    assert isinstance(sessao, SessaoDoNavegador)
    # Usa a aba que o navegador ja abriu, sem abrir outra.
    assert browser.context.abas_novas == 0


def test_navegador_sem_aba_aberta_ganha_uma(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {1: [_requisicao(_API, _DO_PORTAL)]})
    browser.context.pages = []

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)
    assert browser.context.abas_novas == 1


def test_login_cancelado_durante_a_espera_levanta(mocker):
    """O cancelamento do chamador (Ctrl-C) chega ao laco de espera do worker."""
    _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {})
    sessao = SessaoDoNavegador()
    sessao.cancelar.set()

    with pytest.raises(RuntimeError, match="cancelado"):
        login._obter_credencial(0.5, None, sessao)  # noqa: SLF001 - o worker de obter_credencial_govbr


def test_espera_entre_passos_e_de_meio_segundo(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {2: [_requisicao(_API, _DO_PORTAL)]})

    obter_credencial_govbr(timeout=5)

    assert browser.context.page.esperas_ms == [500, 500]


def test_worker_recebe_os_defaults_e_nao_segura_a_saida(mocker):
    """Prazo de 300 s e navegador procurado na maquina; thread daemon nao prende o interpretador."""
    credencial = CredencialPdpj(token())
    vistos = []

    def worker(timeout, navegador, sessao, _cookies_do_sso):
        vistos.append((timeout, navegador, isinstance(sessao, SessaoDoNavegador), threading.current_thread().daemon))
        return credencial

    mocker.patch.object(login, "_obter_credencial", side_effect=worker)

    assert obter_credencial_govbr() == credencial
    assert obter_credencial_govbr(navegador="/opt/edge/msedge") == credencial
    assert vistos == [(300.0, None, True, True), (300.0, "/opt/edge/msedge", True, True)]


def test_requisicao_sem_authorization_e_ignorada():
    captura = _Captura()
    captura.ao_requisitar(_requisicao(_API)[1])
    assert captura.bearer is None


def test_post_fora_do_endpoint_de_token_nao_e_lido():
    captura = _Captura()
    captura.ao_responder(_resposta_token({"access_token": token()}, url=_API)[1])
    captura.ao_responder(_resposta_token({"access_token": token()}, metodo="GET")[1])
    captura.processar()
    assert captura.resultado() is None


@pytest.mark.parametrize("access", ["", 5], ids=["vazio", "numero"])
def test_resposta_de_token_sem_access_texto_e_ignorada(access):
    captura = _Captura()
    captura.ao_responder(_resposta_token({"access_token": access, "refresh_token": "r"})[1])
    captura.processar()
    assert captura.resultado() is None


def _espera_no_portal(captura=None):
    page = types.SimpleNamespace(url=PORTAL_CONSULTA, gotos=[], is_closed=lambda: False)
    page.goto = lambda url, **_kwargs: page.gotos.append(url)
    espera = login._Espera(  # noqa: SLF001 - estado do laco de espera
        cast(Any, page), captura or _Captura(), prazo=1000.0, erro_no_reload=_ErroFalso,
    )
    return espera, page


def test_reload_so_depois_da_espera_contada_da_volta_ao_portal(monkeypatch):
    monkeypatch.setattr(login, "ESPERA_ANTES_DO_RELOAD", 3.0)
    espera, page = _espera_no_portal()
    espera.saiu_do_portal = True

    espera.credencial_pronta(100.0)
    espera.credencial_pronta(102.9)
    assert page.gotos == []
    espera.credencial_pronta(103.0)
    assert page.gotos == [PORTAL_CONSULTA]


def test_so_access_token_espera_o_refresh_ate_o_limite_exato(monkeypatch):
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 5.0)
    captura = _Captura()
    captura.ao_requisitar(_requisicao(_API, _DO_PORTAL)[1])
    espera, _ = _espera_no_portal(captura)

    assert espera.credencial_pronta(10.0) is None
    assert espera.credencial_pronta(14.9) is None
    assert espera.credencial_pronta(15.0) == CredencialPdpj(_DO_PORTAL, None)


_COOKIE_DO_SSO = {"name": "KEYCLOAK_IDENTITY", "value": "sessao", "domain": "sso.cloud.pje.jus.br", "path": "/"}


def test_cookies_do_sso_sao_copiados_antes_de_o_navegador_fechar(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {1: [_requisicao(_API, _DO_PORTAL)]})
    browser.context.cookies_do_navegador = [_COOKIE_DO_SSO]
    cookies: list[dict] = []

    assert obter_credencial_govbr(timeout=5, cookies_do_sso=cookies) == CredencialPdpj(_DO_PORTAL, None)

    assert cookies == [_COOKIE_DO_SSO]
    # Lidos uma vez, no endereco do SSO, com o navegador ainda aberto; fechado no fim.
    assert browser.context.leituras_de_cookies == [(URL_COOKIES_SSO, False)]
    assert browser.processo.encerrado


def test_sem_lista_de_cookies_o_login_nao_le_os_cookies(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {1: [_requisicao(_API, _DO_PORTAL)]})

    obter_credencial_govbr(timeout=5)

    assert browser.context.leituras_de_cookies == []


def test_cookies_ilegiveis_deixam_a_lista_vazia_sem_derrubar_o_login(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {1: [_requisicao(_API, _DO_PORTAL)]})
    browser.context.cookies_do_navegador = _ErroFalso("Target page, context or browser has been closed")
    cookies: list[dict] = []

    assert obter_credencial_govbr(timeout=5, cookies_do_sso=cookies) == CredencialPdpj(_DO_PORTAL, None)

    assert cookies == []


def test_erro_fora_do_playwright_ao_ler_os_cookies_sobe(mocker):
    _, browser = _instalar_playwright_falso(mocker, [PORTAL_CONSULTA], {1: [_requisicao(_API, _DO_PORTAL)]})
    browser.context.cookies_do_navegador = AttributeError("bug")

    with pytest.raises(AttributeError, match="bug"):
        obter_credencial_govbr(timeout=5, cookies_do_sso=[])

    assert browser.processo.encerrado
