"""Login gov.br via CDP direto com um servidor CDP local (sem navegador nem rede)."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import types
from collections.abc import Callable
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
from juscraper.core import cdp
from juscraper.core.cdp import ErroCDP, ErroComandoCDP, ErroNavegacaoCDP, JanelaFechadaCDP, TimeoutCDP
from juscraper.core.navegador import SessaoDoNavegador
from tests._cdp_falso import ServidorCDPLocal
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


def _ev_requisicao(
    request_id: str,
    url: str,
    *,
    bearer: str | None = None,
    metodo: str = "GET",
    nome_cabecalho: str = "Authorization",
) -> tuple[str, dict[str, Any]]:
    headers = {} if bearer is None else {nome_cabecalho: f"Bearer {bearer}"}
    return (
        "Network.requestWillBeSent",
        {"requestId": request_id, "request": {"url": url, "method": metodo, "headers": headers}},
    )


def _ev_extra_info(request_id: str, bearer: str) -> tuple[str, dict[str, Any]]:
    return (
        "Network.requestWillBeSentExtraInfo",
        {"requestId": request_id, "headers": {"Authorization": f"Bearer {bearer}"}},
    )


def _ev_resposta(request_id: str, *, status: int = 200, url: str = _TOKEN) -> tuple[str, dict[str, Any]]:
    return ("Network.responseReceived", {"requestId": request_id, "response": {"url": url, "status": status}})


def _ev_fim(request_id: str) -> tuple[str, dict[str, Any]]:
    return ("Network.loadingFinished", {"requestId": request_id})


def _ev_falha(request_id: str) -> tuple[str, dict[str, Any]]:
    return ("Network.loadingFailed", {"requestId": request_id})


def _sequencia_token(
    request_id: str,
    *,
    status: int = 200,
    url: str = _TOKEN,
    metodo: str = "POST",
) -> list[tuple[str, dict[str, Any]]]:
    return [
        _ev_requisicao(request_id, url, metodo=metodo),
        _ev_resposta(request_id, status=status, url=url),
        _ev_fim(request_id),
    ]


class _PaginaFalsa:
    """Dublê síncrono de ``PaginaCDP`` para testes de passos, relógio e reload determinísticos."""

    def __init__(
        self,
        urls: list[str],
        eventos: dict[int | str, list[tuple[str, dict[str, Any]]]],
        *,
        corpos: dict[str, bytes | Exception] | None = None,
        fecha_no_passo: int | None = None,
    ) -> None:
        self._urls = urls
        self._eventos = eventos
        self._corpos = corpos or {}
        self._fecha_no_passo = fecha_no_passo
        self._handlers: dict[str, list[Callable[[dict[str, Any]], None]]] = {}
        self._fila: list[tuple[str, dict[str, Any]]] = []
        self.passo = 0
        self.comandos: list[str] = []
        self.navegacoes: list[tuple[str, float]] = []
        self.esperas: list[float] = []

    @property
    def url(self) -> str:
        return self._urls[min(self.passo, len(self._urls) - 1)]

    @property
    def fechada(self) -> bool:
        return self._fecha_no_passo is not None and self.passo >= self._fecha_no_passo

    def on(self, metodo: str, handler: Callable[[dict[str, Any]], None]) -> None:
        self._handlers.setdefault(metodo, []).append(handler)

    def enviar(self, metodo: str, params: dict[str, Any] | None = None, *, timeout: float = 30.0) -> dict[str, Any]:
        del params, timeout
        self.comandos.append(metodo)
        return {}

    def navegar(self, url: str, *, timeout: float = 30.0) -> None:
        self.navegacoes.append((url, timeout))
        if len(self.navegacoes) > 1:
            self._fila.extend(self._eventos.get("reload", []))

    def corpo_da_resposta(self, request_id: str, *, timeout: float = 10.0) -> bytes:
        del timeout
        valor = self._corpos[request_id]
        if isinstance(valor, Exception):
            raise valor
        return valor

    def despachar_eventos(self) -> None:
        while self._fila:
            metodo, params = self._fila.pop(0)
            for handler in self._handlers.get(metodo, ()):
                handler(params)

    def aguardar(self, segundos: float) -> None:
        self.esperas.append(segundos)
        self.passo += 1
        self._fila.extend(self._eventos.get(self.passo, []))
        self.despachar_eventos()


def _instalar_pagina_falsa(
    mocker,
    urls: list[str],
    eventos: dict[int | str, list[tuple[str, dict[str, Any]]]],
    *,
    corpos: dict[str, bytes | Exception] | None = None,
    fecha_no_passo: int | None = None,
) -> tuple[_PaginaFalsa, ProcessoDoNavegadorFalso]:
    pagina = _PaginaFalsa(urls, eventos, corpos=corpos, fecha_no_passo=fecha_no_passo)
    processo = ProcessoDoNavegadorFalso()
    mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")

    @contextmanager
    def pagina_cdp_falsa(_executavel, *, prefixo, sessao, timeout_conexao=15.0):
        del prefixo, timeout_conexao
        sessao.processo = cast(Any, processo)
        try:
            yield pagina
        finally:
            processo.encerrado = True

    mocker.patch.object(login, "pagina_cdp", side_effect=pagina_cdp_falsa)
    return pagina, processo


@pytest.fixture(autouse=True)
def _sem_esperas(monkeypatch):
    monkeypatch.setattr(login, "ESPERA_ANTES_DO_RELOAD", 0.0)
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 0.0)


# ---------------------------------------------------------------------------
# Fluxo ponta a ponta com servidor CDP real (HTTP /json + WebSocket em 127.0.0.1)
# ---------------------------------------------------------------------------


def test_funciona_sem_playwright_instalado_com_servidor_cdp_local(mocker, extra_ausente):
    """``auth_govbr()`` usa CDP direto e funciona mesmo sem o extra ``juscraper[navegador]``."""
    extra_ausente("playwright")
    processo = ProcessoDoNavegadorFalso()

    def ao_comando(ws, cmd):
        if cmd["method"] != "Page.navigate":
            return False
        ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
        ws.send(json.dumps({"method": "Page.frameNavigated", "params": {"frame": {"id": "main", "url": _SSO}}}))
        ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
        for metodo, params in _sequencia_token("tok-1"):
            ws.send(json.dumps({"method": metodo, "params": params}))
        return True

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor:
        servidor.corpos["tok-1"] = {
            "body": json.dumps({"access_token": "acesso", "refresh_token": "renovacao"}),
            "base64Encoded": False,
        }
        mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))

        assert obter_credencial_govbr(timeout=5) == CredencialPdpj("acesso", "renovacao")

    metodos = [c["method"] for c in servidor.comandos]
    assert metodos[:3] == ["Page.enable", "Network.enable", "Page.navigate"]
    assert "Network.getResponseBody" in metodos
    assert processo.encerrado


def test_resposta_de_token_em_base64_com_servidor_cdp_local(mocker):
    processo = ProcessoDoNavegadorFalso()
    payload = json.dumps({"access_token": "acesso-b64", "refresh_token": "refresh-b64"}).encode("utf-8")

    def ao_comando(ws, cmd):
        if cmd["method"] != "Page.navigate":
            return False
        ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
        ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
        for metodo, params in _sequencia_token("tok-b64"):
            ws.send(json.dumps({"method": metodo, "params": params}))
        return True

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor:
        servidor.corpos["tok-b64"] = {"body": base64.b64encode(payload).decode("ascii"), "base64Encoded": True}
        mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))

        assert obter_credencial_govbr(timeout=5) == CredencialPdpj("acesso-b64", "refresh-b64")

    assert processo.encerrado


def test_login_abre_o_navegador_informado_num_perfil_temporario(mocker):
    processo = ProcessoDoNavegadorFalso()
    perfis: list[Path] = []

    def ao_comando(ws, cmd):
        if cmd["method"] != "Page.navigate":
            return False
        ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
        ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
        metodo, params = _ev_requisicao("req-1", _API, bearer=_DO_PORTAL)
        ws.send(json.dumps({"method": metodo, "params": params}))
        return True

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor:
        def abrir(executavel, perfil, sessao):
            assert executavel == "/usr/bin/google-chrome"
            assert isinstance(sessao, SessaoDoNavegador)
            perfis.append(perfil)
            return processo, servidor.porta_http

        localizar = mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(cdp, "abrir_navegador", side_effect=abrir)

        assert obter_credencial_govbr(timeout=5, navegador="/opt/edge/msedge") == CredencialPdpj(_DO_PORTAL, None)

    localizar.assert_called_once_with(
        "/opt/edge/msedge", uso="o login pelo gov.br", parametro="auth_govbr(navegador=...)"
    )
    assert len(perfis) == 1
    assert not perfis[0].exists()
    assert servidor.abas_criadas == 0
    assert processo.encerrado


def test_navegador_sem_aba_aberta_ganha_uma(mocker):
    processo = ProcessoDoNavegadorFalso()

    def ao_comando(ws, cmd):
        if cmd["method"] != "Page.navigate":
            return False
        ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
        ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
        metodo, params = _ev_requisicao("req-1", _API, bearer=_DO_PORTAL)
        ws.send(json.dumps({"method": metodo, "params": params}))
        return True

    with ServidorCDPLocal(alvos_iniciais=[], ao_comando=ao_comando) as servidor:
        mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))

        assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)

    assert servidor.abas_criadas == 1
    assert processo.encerrado


def test_erro_de_rede_na_abertura_sobe_na_hora(mocker):
    processo = ProcessoDoNavegadorFalso()
    with ServidorCDPLocal() as servidor:
        servidor.erro_navegacao = "net::ERR_NAME_NOT_RESOLVED"
        mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))
        inicio = time.monotonic()

        with pytest.raises(ErroNavegacaoCDP, match="ERR_NAME_NOT_RESOLVED"):
            obter_credencial_govbr(timeout=5)

    assert time.monotonic() - inicio < 2
    assert processo.encerrado


def test_janela_fechada_pelo_websocket_levanta(mocker):
    processo = ProcessoDoNavegadorFalso()

    def ao_comando(ws, cmd):
        if cmd["method"] != "Page.navigate":
            return False
        ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
        ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
        ws.close()
        return True

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor:
        mocker.patch.object(login, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))

        with pytest.raises(RuntimeError, match="fechada"):
            obter_credencial_govbr(timeout=5)

    assert processo.encerrado


# ---------------------------------------------------------------------------
# Regras do laço de login, captura, reload, timeouts e cancelamento
# ---------------------------------------------------------------------------


def test_so_o_cabecalho_da_access_sem_refresh_e_ignora_host_de_fora(mocker):
    _, processo = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [_ev_requisicao("r1", "https://www.gov.br/api", bearer=_DE_FORA)],
            2: [_ev_requisicao("r2", _API, bearer=_DO_PORTAL, nome_cabecalho="Authorization")],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)
    assert processo.encerrado


def test_bearer_em_request_will_be_sent_extra_info_e_capturado(mocker):
    _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [
                _ev_requisicao("r1", "https://www.gov.br/api"),
                _ev_extra_info("r1", _DE_FORA),
            ],
            2: [
                _ev_requisicao("r2", _API),
                _ev_extra_info("r2", _DO_PORTAL),
            ],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


def test_corpo_de_token_descartado_pelo_navegador_nao_derruba_o_login(mocker):
    """O ``ErroComandoCDP`` na leitura do corpo é ignorado, e a resposta seguinte vale."""
    _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: _sequencia_token("t1"),
            2: _sequencia_token("t2"),
        },
        corpos={
            "t1": ErroComandoCDP("Network.getResponseBody", "No resource with given identifier found", -32000),
            "t2": json.dumps({"access_token": "acesso", "refresh_token": "renovacao"}).encode(),
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj("acesso", "renovacao")


def test_resposta_de_token_com_erro_e_ignorada(mocker):
    _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: _sequencia_token("t1", status=400),
            2: [_ev_requisicao("r2", _API, bearer=_DO_PORTAL)],
        },
        corpos={"t1": json.dumps({"access_token": "nao-deveria"}).encode()},
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


def test_resposta_de_token_que_falha_no_carregamento_e_ignorada(mocker):
    _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [
                _ev_requisicao("t1", _TOKEN, metodo="POST"),
                _ev_resposta("t1", status=200),
                _ev_falha("t1"),
            ],
            2: [_ev_requisicao("r2", _API, bearer=_DO_PORTAL)],
        },
        corpos={"t1": json.dumps({"access_token": "nao-deveria"}).encode()},
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


def test_volta_ao_portal_sem_token_recarrega_a_consulta_uma_vez(mocker):
    pagina, _ = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {"reload": [_ev_requisicao("r1", _API, bearer=_APOS_RELOAD)]},
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert [url for url, _ in pagina.navegacoes] == [PORTAL_CONSULTA, PORTAL_CONSULTA]


def test_portal_sem_token_nao_repete_reload_ate_o_prazo(mocker, monkeypatch):
    monkeypatch.setattr(login, "ESPERA_ANTES_DO_RELOAD", 2.0)
    pagina, processo = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {},
    )
    monkeypatch.setattr(login, "time", types.SimpleNamespace(monotonic=lambda: pagina.passo * 0.5))
    navegar = mocker.spy(login, "_navegar")

    with pytest.raises(RuntimeError, match="nao terminou em 12s"):
        obter_credencial_govbr(timeout=12)

    assert pagina.passo == 24
    assert navegar.call_count == 2
    assert [url for url, _ in pagina.navegacoes] == [PORTAL_CONSULTA, PORTAL_CONSULTA]
    assert processo.encerrado


def test_sem_token_ate_o_prazo_levanta_e_fecha_o_navegador(mocker):
    _, processo = _instalar_pagina_falsa(mocker, [PORTAL_CONSULTA], {})
    mocker.patch("juscraper.aggregators._pdpj_sso.login.time.monotonic", side_effect=[0.0, 0.0, 0.0, 0.0, 500.0])

    with pytest.raises(RuntimeError, match=r"auth\(token\)"):
        obter_credencial_govbr(timeout=300)

    assert processo.encerrado


def test_janela_fechada_levanta(mocker):
    _, processo = _instalar_pagina_falsa(mocker, [PORTAL_CONSULTA, _SSO], {}, fecha_no_passo=2)

    with pytest.raises(RuntimeError, match="fechada"):
        obter_credencial_govbr(timeout=5)

    assert processo.encerrado


def test_janela_fechada_ao_habilitar_dominios_levanta(mocker):
    pagina, processo = _instalar_pagina_falsa(mocker, [PORTAL_CONSULTA], {})
    mocker.patch.object(pagina, "enviar", side_effect=JanelaFechadaCDP("fechou"))

    with pytest.raises(RuntimeError, match="fechada"):
        obter_credencial_govbr(timeout=5)

    assert processo.encerrado


def test_janela_fechada_ao_ler_corpo_do_token_levanta(mocker):
    _, processo = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {1: _sequencia_token("t1")},
        corpos={"t1": JanelaFechadaCDP("fechou")},
    )

    with pytest.raises(RuntimeError, match="fechada"):
        obter_credencial_govbr(timeout=5)

    assert processo.encerrado


def test_bearer_que_nao_e_jwt_e_ignorado(mocker):
    _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            1: [_ev_requisicao("r1", _API, bearer="undefined")],
            2: [_ev_requisicao("r2", _API, bearer=_DO_PORTAL)],
        },
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


def test_com_bearer_espera_a_resposta_de_token_para_ter_o_refresh(mocker, monkeypatch):
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 30.0)
    _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {
            2: [_ev_requisicao("r1", _API, bearer=_DO_PORTAL)],
            4: _sequencia_token("t1"),
        },
        corpos={"t1": json.dumps({"access_token": _DO_PORTAL, "refresh_token": "renovacao"}).encode()},
    )

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, "renovacao")


def test_so_access_token_retorna_apos_espera_pelo_refresh_antes_do_prazo(mocker, monkeypatch):
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 2.25)
    pagina, processo = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {2: [_ev_requisicao("r1", _API, bearer=_DO_PORTAL)]},
    )
    monkeypatch.setattr(login, "time", types.SimpleNamespace(monotonic=lambda: pagina.passo * 0.5))

    assert obter_credencial_govbr(timeout=12) == CredencialPdpj(_DO_PORTAL, None)

    assert pagina.passo * 0.5 == 3.5
    assert [url for url, _ in pagina.navegacoes] == [PORTAL_CONSULTA]
    assert processo.encerrado


def test_reload_lento_nao_interrompe_a_espera(mocker):
    pagina, processo = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_ev_requisicao("r1", _API, bearer=_APOS_RELOAD)]},
    )
    navegar_original = pagina.navegar

    def navegar(url, *, timeout=30.0):
        navegar_original(url, timeout=timeout)
        if len(pagina.navegacoes) > 1:
            raise TimeoutCDP("Timeout 30.0s")

    mocker.patch.object(pagina, "navegar", side_effect=navegar)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert processo.encerrado


def test_cancelamento_encerra_a_espera():
    cancelar = threading.Event()
    cancelar.set()
    pagina = _PaginaFalsa([PORTAL_CONSULTA], {})

    with pytest.raises(RuntimeError, match="cancelado"):
        _esperar_credencial(cast(Any, pagina), _Captura(cast(Any, pagina)), 5, cancelar)


@pytest.mark.usefixtures("ctrl_c_ativo")
@pytest.mark.skipif(sys.platform == "win32", reason="signal.pthread_kill nao existe no Windows")
def test_ctrl_c_chega_ao_chamador_sem_esperar_o_worker(mocker):
    preso, cancelado = threading.Event(), threading.Event()

    def worker(_timeout, _navegador, sessao):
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
    cancelado = threading.Event()

    def worker(_timeout, _navegador, sessao):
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
    assert _timeout_de_navegacao(prazo=1000.0, agora=0.0) == login.TIMEOUT_NAVEGACAO
    assert _timeout_de_navegacao(prazo=10.0, agora=5.0) == 5.0
    assert _timeout_de_navegacao(prazo=10.0, agora=9.9) == 1.0


def test_toda_navegacao_do_portal_respeita_o_teto(mocker):
    pagina, _ = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {"reload": [_ev_requisicao("r1", _API, bearer=_APOS_RELOAD)]},
    )

    obter_credencial_govbr(timeout=300)

    timeouts = [t for _, t in pagina.navegacoes]
    assert len(timeouts) == 2
    assert all(t <= login.TIMEOUT_NAVEGACAO for t in timeouts)
    assert timeouts[0] == login.TIMEOUT_NAVEGACAO


def test_abertura_lenta_do_portal_nao_interrompe_a_espera(mocker):
    pagina, _ = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, PORTAL_CONSULTA],
        {2: [_ev_requisicao("r1", _API, bearer=_DO_PORTAL)]},
    )
    navegar_original = pagina.navegar

    def navegar(url, *, timeout=30.0):
        navegar_original(url, timeout=timeout)
        raise TimeoutCDP("Timeout 30.0s")

    mocker.patch.object(pagina, "navegar", side_effect=navegar)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_DO_PORTAL, None)


@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT enviado ao proprio processo")
def test_ctrl_c_com_worker_preso_nao_segura_a_saida_do_interpretador():
    """O worker é daemon: o processo sai logo depois do Ctrl-C, sem esperar a navegação presa."""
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


def test_janela_fechada_durante_a_navegacao_diz_que_fechou(mocker):
    pagina, _ = _instalar_pagina_falsa(mocker, [PORTAL_CONSULTA], {}, fecha_no_passo=0)
    mocker.patch.object(pagina, "navegar", side_effect=JanelaFechadaCDP("Target closed"))

    with pytest.raises(RuntimeError, match="fechada"):
        obter_credencial_govbr(timeout=5)


def test_reload_interrompido_por_outra_navegacao_nao_derruba_o_login(mocker):
    pagina, processo = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_ev_requisicao("r1", _API, bearer=_APOS_RELOAD)]},
    )
    navegar_original = pagina.navegar

    def navegar(url, *, timeout=30.0):
        navegar_original(url, timeout=timeout)
        if len(pagina.navegacoes) > 1:
            raise ErroNavegacaoCDP("net::ERR_ABORTED")

    mocker.patch.object(pagina, "navegar", side_effect=navegar)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert processo.encerrado


def test_erro_fora_do_cdp_no_reload_sobe(mocker):
    pagina, _ = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_ev_requisicao("r1", _API, bearer=_APOS_RELOAD)]},
    )
    navegar_original = pagina.navegar

    def navegar(url, *, timeout=30.0):
        navegar_original(url, timeout=timeout)
        if len(pagina.navegacoes) > 1:
            raise AttributeError("bug no reload")

    mocker.patch.object(pagina, "navegar", side_effect=navegar)

    with pytest.raises(AttributeError, match="bug no reload"):
        obter_credencial_govbr(timeout=5)


def test_log_do_reload_tolerado_nao_registra_a_mensagem(mocker, caplog):
    pagina, _ = _instalar_pagina_falsa(
        mocker,
        [PORTAL_CONSULTA, _SSO, "https://portaldeservicos.pdpj.jus.br/home"],
        {6: [_ev_requisicao("r1", _API, bearer=_APOS_RELOAD)]},
    )
    navegar_original = pagina.navegar

    def navegar(url, *, timeout=30.0):
        navegar_original(url, timeout=timeout)
        if len(pagina.navegacoes) > 1:
            raise ErroCDP("https://portaldeservicos.pdpj.jus.br/home#code=segredo")

    mocker.patch.object(pagina, "navegar", side_effect=navegar)
    caplog.set_level("DEBUG", logger=login.logger.name)

    assert obter_credencial_govbr(timeout=5) == CredencialPdpj(_APOS_RELOAD, None)
    assert "ErroCDP" in caplog.text
    assert "segredo" not in caplog.text


def test_captura_guarda_o_primeiro_bearer_e_ignora_cabecalho_que_nao_e_bearer():
    captura = _Captura(cast(Any, _PaginaFalsa([], {})))
    primeiro, segundo = token(sub="primeiro"), token(sub="segundo")

    captura.ao_requisitar(
        {"requestId": "r0", "request": {"url": _API, "method": "GET", "headers": {"authorization": "Basic abc"}}}
    )
    assert captura.bearer is None
    captura.ao_requisitar(_ev_requisicao("r1", _API, bearer=primeiro)[1])
    captura.ao_requisitar(_ev_requisicao("r2", _API, bearer=segundo)[1])

    assert captura.bearer == primeiro


def test_resposta_de_token_sem_refresh_vence_o_bearer():
    acesso = token(sub="do-sso")
    pagina = _PaginaFalsa([], {}, corpos={"t1": json.dumps({"access_token": acesso}).encode()})
    captura = _Captura(cast(Any, pagina))
    captura.ao_requisitar(_ev_requisicao("r1", _API, bearer=token(sub="do-portal"))[1])
    for metodo, params in _sequencia_token("t1"):
        getattr(
            captura,
            {
                "Network.requestWillBeSent": "ao_requisitar",
                "Network.responseReceived": "ao_responder",
                "Network.loadingFinished": "ao_terminar_carregamento",
            }[metodo],
        )(params)

    captura.processar()

    assert captura.resultado() == CredencialPdpj(acesso)


@pytest.mark.parametrize(
    "resposta",
    [b"nao e JSON", ErroComandoCDP("Network.getResponseBody", "corpo descartado", -32000)],
)
def test_corpo_ilegivel_vira_dicionario_vazio(resposta):
    pagina = _PaginaFalsa([], {}, corpos={"t1": resposta})
    assert _corpo_json(cast(Any, pagina), "t1") == {}


def test_erro_fora_dos_de_leitura_sobe():
    pagina = _PaginaFalsa([], {}, corpos={"t1": KeyError("bug")})
    with pytest.raises(KeyError):
        _corpo_json(cast(Any, pagina), "t1")


def test_corpo_que_nao_e_objeto_vira_dicionario_vazio():
    pagina = _PaginaFalsa([], {}, corpos={"t1": b'["lista"]'})
    assert _corpo_json(cast(Any, pagina), "t1") == {}


def test_espera_interrompida_com_janela_fechada_diz_que_fechou():
    pagina = types.SimpleNamespace(aguardar=lambda _s: (_ for _ in ()).throw(JanelaFechadaCDP("fechou")))
    with pytest.raises(RuntimeError, match="janela"):
        _aguardar(cast(Any, pagina))


def test_espera_interrompida_por_cancelamento_diz_cancelado():
    cancelar = threading.Event()
    cancelar.set()
    pagina = types.SimpleNamespace(aguardar=lambda _s: (_ for _ in ()).throw(JanelaFechadaCDP("fechou")))
    with pytest.raises(RuntimeError, match="cancelado"):
        _aguardar(cast(Any, pagina), cancelar)


def test_login_cancelado_durante_a_espera_levanta(mocker):
    _instalar_pagina_falsa(mocker, [PORTAL_CONSULTA], {})
    sessao = SessaoDoNavegador()
    sessao.cancelar.set()

    with pytest.raises(RuntimeError, match="cancelado"):
        login._obter_credencial(0.5, None, sessao)  # noqa: SLF001 - o worker de obter_credencial_govbr


def test_espera_entre_passos_e_de_meio_segundo(mocker):
    pagina, _ = _instalar_pagina_falsa(
        mocker, [PORTAL_CONSULTA], {2: [_ev_requisicao("r1", _API, bearer=_DO_PORTAL)]}
    )

    obter_credencial_govbr(timeout=5)

    assert pagina.esperas == [0.5, 0.5]


def test_worker_recebe_os_defaults_e_nao_segura_a_saida(mocker):
    credencial = CredencialPdpj(token())
    vistos = []

    def worker(timeout, navegador, sessao):
        vistos.append((timeout, navegador, isinstance(sessao, SessaoDoNavegador), threading.current_thread().daemon))
        return credencial

    mocker.patch.object(login, "_obter_credencial", side_effect=worker)

    assert obter_credencial_govbr() == credencial
    assert obter_credencial_govbr(navegador="/opt/edge/msedge") == credencial
    assert vistos == [(300.0, None, True, True), (300.0, "/opt/edge/msedge", True, True)]


def test_requisicao_sem_authorization_e_ignorada():
    captura = _Captura(cast(Any, _PaginaFalsa([], {})))
    captura.ao_requisitar(_ev_requisicao("r1", _API)[1])
    assert captura.bearer is None


def _entregar_a_captura(captura: _Captura, eventos: list[tuple[str, dict[str, Any]]]) -> None:
    handlers = {
        "Network.requestWillBeSent": captura.ao_requisitar,
        "Network.requestWillBeSentExtraInfo": captura.ao_enviar_cabecalhos_extras,
        "Network.responseReceived": captura.ao_responder,
        "Network.loadingFinished": captura.ao_terminar_carregamento,
        "Network.loadingFailed": captura.ao_falhar_carregamento,
    }
    for metodo, params in eventos:
        handlers[metodo](params)


def test_post_fora_do_endpoint_de_token_ou_redirecionado_nao_e_lido():
    pagina = _PaginaFalsa(
        [], {}, corpos={"r1": b'{"access_token":"a"}', "r2": b'{"access_token":"b"}', "r3": b'{"access_token":"c"}'}
    )
    captura = _Captura(cast(Any, pagina))
    # POST fora do endpoint de token
    _entregar_a_captura(captura, _sequencia_token("r1", url=_API))
    # GET no endpoint de token
    _entregar_a_captura(captura, _sequencia_token("r2", metodo="GET"))
    # POST redirecionado para GET
    captura.ao_requisitar(_ev_requisicao("r3", _TOKEN, metodo="POST")[1])
    captura.ao_requisitar(_ev_requisicao("r3", _TOKEN, metodo="GET")[1])
    captura.ao_responder(_ev_resposta("r3")[1])
    captura.ao_terminar_carregamento(_ev_fim("r3")[1])
    captura.processar()
    assert captura.resultado() is None


def test_eventos_malformados_sao_ignorados():
    captura = _Captura(cast(Any, _PaginaFalsa([], {})))
    captura.ao_requisitar({})
    captura.ao_enviar_cabecalhos_extras({})
    captura.ao_responder({})
    captura.ao_terminar_carregamento({})
    captura.ao_falhar_carregamento({})
    assert captura.resultado() is None


@pytest.mark.parametrize("access", ["", 5], ids=["vazio", "numero"])
def test_resposta_de_token_sem_access_texto_e_ignorada(access):
    pagina = _PaginaFalsa([], {}, corpos={"t1": json.dumps({"access_token": access, "refresh_token": "r"}).encode()})
    captura = _Captura(cast(Any, pagina))
    for metodo, params in _sequencia_token("t1"):
        getattr(
            captura,
            {
                "Network.requestWillBeSent": "ao_requisitar",
                "Network.responseReceived": "ao_responder",
                "Network.loadingFinished": "ao_terminar_carregamento",
            }[metodo],
        )(params)
    captura.processar()
    assert captura.resultado() is None


def _espera_no_portal(captura=None):
    pagina = _PaginaFalsa([PORTAL_CONSULTA], {})
    espera = login._Espera(  # noqa: SLF001 - estado do laco de espera
        cast(Any, pagina), captura or _Captura(cast(Any, pagina)), prazo=1000.0,
    )
    return espera, pagina


def test_reload_so_depois_da_espera_contada_da_volta_ao_portal(monkeypatch):
    monkeypatch.setattr(login, "ESPERA_ANTES_DO_RELOAD", 3.0)
    espera, pagina = _espera_no_portal()
    espera.saiu_do_portal = True

    espera.credencial_pronta(100.0)
    espera.credencial_pronta(102.9)
    assert pagina.navegacoes == []
    espera.credencial_pronta(103.0)
    assert [url for url, _ in pagina.navegacoes] == [PORTAL_CONSULTA]


def test_so_access_token_espera_o_refresh_ate_o_limite_exato(monkeypatch):
    monkeypatch.setattr(login, "ESPERA_PELO_REFRESH", 5.0)
    captura = _Captura(cast(Any, _PaginaFalsa([], {})))
    captura.ao_requisitar(_ev_requisicao("r1", _API, bearer=_DO_PORTAL)[1])
    espera, _ = _espera_no_portal(captura)

    assert espera.credencial_pronta(10.0) is None
    assert espera.credencial_pronta(14.9) is None
    assert espera.credencial_pronta(15.0) == CredencialPdpj(_DO_PORTAL, None)
