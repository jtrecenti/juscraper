"""Cliente CDP direto (:mod:`juscraper.core.cdp`) contra um servidor WebSocket/HTTP local."""
from __future__ import annotations

import base64
import json
import socket
import threading
from pathlib import Path
from typing import Any, cast

import pytest

from juscraper.core import cdp
from juscraper.core.cdp import (
    ErroCDP,
    ErroComandoCDP,
    ErroNavegacaoCDP,
    JanelaFechadaCDP,
    PaginaCDP,
    TimeoutCDP,
    pagina_cdp,
)
from juscraper.core.navegador import SessaoDoNavegador
from tests._cdp_falso import ServidorCDPLocal
from tests._helpers import ProcessoDoNavegadorFalso


def _porta_livre_fechada() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_pagina_cdp_descobre_aba_navega_e_encerra_navegador(mocker):
    processo = ProcessoDoNavegadorFalso()
    perfil_visto: list[Path] = []
    sessao = SessaoDoNavegador()

    with ServidorCDPLocal() as servidor:
        def abrir(executavel, perfil, s):
            assert executavel == "/usr/bin/chrome"
            assert s is sessao
            perfil_visto.append(perfil)
            return processo, servidor.porta_http

        mocker.patch.object(cdp, "abrir_navegador", side_effect=abrir)

        with pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-teste-", sessao=sessao) as pagina:
            assert pagina.url == "about:blank"
            aberta = not pagina.fechada
            assert aberta
            pagina.enviar("Page.enable")
            pagina.navegar("https://exemplo.jus.br/consulta", timeout=5.0)
            assert pagina.url == "https://exemplo.jus.br/consulta"

    assert pagina.fechada
    assert processo.encerrado
    assert len(perfil_visto) == 1
    assert not perfil_visto[0].exists()


def test_pagina_cdp_cria_aba_quando_json_list_nao_tem_target_page(mocker):
    processo = ProcessoDoNavegadorFalso()
    alvos = [{"id": "sw-1", "type": "service_worker", "url": "https://x/sw.js", "webSocketDebuggerUrl": "ws://x"}]
    with ServidorCDPLocal(alvos_iniciais=alvos) as servidor:
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))
        with pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=SessaoDoNavegador()) as pagina:
            assert pagina.url == "about:blank"

    assert servidor.abas_criadas == 1
    assert ("PUT", "/json/new?about:blank") in servidor.pedidos_http
    assert processo.encerrado


def test_pagina_cdp_repete_descoberta_apos_respostas_invalidas(mocker, monkeypatch):
    monkeypatch.setattr(cdp, "_INTERVALO_CONSULTA_ALVOS", 0.0)
    processo = ProcessoDoNavegadorFalso()
    respostas = [
        (500, b"erro"),
        (200, b"nao e json"),
        (200, b'{"nao": "lista"}'),
    ]
    with ServidorCDPLocal(respostas_list=respostas) as servidor:
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))
        with pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=SessaoDoNavegador()) as pagina:
            assert pagina.url == "about:blank"

    assert len([p for p in servidor.pedidos_http if p == ("GET", "/json/list")]) == 4


def test_pagina_cdp_repete_quando_criacao_de_aba_falha_antes_de_dar_certo(mocker, monkeypatch):
    monkeypatch.setattr(cdp, "_INTERVALO_CONSULTA_ALVOS", 0.0)
    processo = ProcessoDoNavegadorFalso()
    respostas_new = [
        (500, b"erro"),
        (200, b"nao e json"),
        (200, b'{"type": "page"}'),
    ]
    with ServidorCDPLocal(alvos_iniciais=[], respostas_new=respostas_new) as servidor:
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))
        with pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=SessaoDoNavegador()) as pagina:
            assert pagina.url == "about:blank"

    assert servidor.abas_criadas == 4


def test_pagina_cdp_ignora_proxy_do_ambiente_no_loopback(mocker, monkeypatch):
    for variavel in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(variavel, "http://127.0.0.1:1")
    processo = ProcessoDoNavegadorFalso()
    with ServidorCDPLocal() as servidor:
        mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, servidor.porta_http))
        with pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=SessaoDoNavegador()) as pagina:
            assert pagina.enviar("Page.enable") == {}


def test_pagina_cdp_processo_que_fecha_na_descoberta_levanta(mocker):
    processo = ProcessoDoNavegadorFalso()
    processo.encerrado = True
    mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, _porta_livre_fechada()))

    with (
        pytest.raises(RuntimeError, match="fechou antes de abrir a conexao CDP"),
        pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=SessaoDoNavegador()),
    ):
        pass


def test_pagina_cdp_cancelada_na_descoberta_levanta_e_encerra(mocker):
    processo = ProcessoDoNavegadorFalso()
    sessao = SessaoDoNavegador()
    sessao.cancelar.set()
    mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, _porta_livre_fechada()))

    with (
        pytest.raises(RuntimeError, match="cancelada"),
        pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=sessao),
    ):
        pass

    assert processo.encerrado


def test_pagina_cdp_timeout_na_descoberta_levanta_e_encerra(mocker, monkeypatch):
    monkeypatch.setattr(cdp, "_INTERVALO_CONSULTA_ALVOS", 0.01)
    processo = ProcessoDoNavegadorFalso()
    mocker.patch.object(cdp, "abrir_navegador", return_value=(processo, _porta_livre_fechada()))

    with (
        pytest.raises(RuntimeError, match="nao respondeu no endpoint CDP"),
        pagina_cdp("/usr/bin/chrome", prefixo="juscraper-cdp-", sessao=SessaoDoNavegador(), timeout_conexao=0.05),
    ):
        pass

    assert processo.encerrado


def test_conectar_em_porta_recusada_levanta_erro_cdp():
    porta = _porta_livre_fechada()
    with (
        pytest.raises(ErroCDP, match="conectar ao WebSocket CDP"),
        PaginaCDP.conectar(f"ws://127.0.0.1:{porta}/devtools/page/1", timeout=1.0),
    ):
        pass


def test_enviar_preserva_eventos_intercalados_e_ignora_id_antigo():
    eventos_vistos: list[dict[str, Any]] = []

    def ao_comando(ws, cmd):
        if cmd["method"] == "Custom.teste":
            ws.send(json.dumps({"id": 9999, "result": {"antigo": True}}))
            ws.send(json.dumps({"method": "Network.requestWillBeSent", "params": {"requestId": "r1"}}))
            ws.send(json.dumps({"id": cmd["id"], "result": {"ok": True}}))
            return True
        return False

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        pagina.on("Network.requestWillBeSent", eventos_vistos.append)
        assert pagina.enviar("Custom.teste") == {"ok": True}
        # Os eventos recebidos durante o comando só são despachados fora dele, sem reentrância.
        assert eventos_vistos == []
        pagina.despachar_eventos()
        assert eventos_vistos == [{"requestId": "r1"}]


def test_enviar_erro_do_navegador_vira_erro_comando_cdp():
    def ao_comando(ws, cmd):
        if cmd["method"] == "Falha.dict":
            ws.send(json.dumps({"id": cmd["id"], "error": {"code": -32000, "message": "sem corpo"}}))
            return True
        if cmd["method"] == "Falha.texto":
            ws.send(json.dumps({"id": cmd["id"], "error": "erro bruto"}))
            return True
        return False

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        with pytest.raises(ErroComandoCDP, match=r"-32000.*sem corpo") as info:
            pagina.enviar("Falha.dict")
        assert info.value.metodo == "Falha.dict"
        assert info.value.codigo == -32000

        with pytest.raises(ErroComandoCDP, match="erro bruto") as info_texto:
            pagina.enviar("Falha.texto")
        assert info_texto.value.codigo is None


def test_enviar_sem_resposta_no_prazo_levanta_timeout_cdp():
    def ao_comando(_ws, cmd):
        return cmd["method"] == "Lento.nunca"

    with (
        ServidorCDPLocal(ao_comando=ao_comando) as servidor,
        PaginaCDP.conectar(servidor.ws_url) as pagina,
        pytest.raises(TimeoutCDP, match=r"Lento\.nunca"),
    ):
        pagina.enviar("Lento.nunca", timeout=0.05)


def test_enviar_com_aba_fechada_ou_detached_levanta_janela_fechada():
    def ao_comando(ws, cmd):
        if cmd["method"] == "Detached.agora":
            ws.send(json.dumps({"method": "Inspector.detached", "params": {"reason": "target_closed"}}))
            return True
        return False

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        with pytest.raises(JanelaFechadaCDP):
            pagina.enviar("Detached.agora")
        assert pagina.fechada
        with pytest.raises(JanelaFechadaCDP):
            pagina.enviar("Page.enable")


def test_navegar_erro_de_rede_levanta_erro_navegacao_cdp():
    with ServidorCDPLocal() as servidor:
        servidor.erro_navegacao = "net::ERR_NAME_NOT_RESOLVED"
        with PaginaCDP.conectar(servidor.ws_url) as pagina, pytest.raises(ErroNavegacaoCDP) as info:
            pagina.navegar("https://nao-existe.invalid/")
        assert info.value.erro == "net::ERR_NAME_NOT_RESOLVED"


def test_navegar_no_mesmo_documento_nao_espera_dom_content_loaded():
    with ServidorCDPLocal() as servidor:
        servidor.omitir_loader_id = True
        with PaginaCDP.conectar(servidor.ws_url) as pagina:
            pagina.navegar("https://exemplo.jus.br/consulta#secao", timeout=0.5)
            assert pagina.url == "https://exemplo.jus.br/consulta#secao"


def test_navegar_aceita_dom_content_loaded_chegando_antes_da_resposta():
    def ao_comando(ws, cmd):
        if cmd["method"] == "Page.navigate":
            ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
            ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
            return True
        return False

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        pagina.navegar("https://exemplo.jus.br/", timeout=0.5)


def test_navegar_sem_dom_content_loaded_levanta_timeout_cdp():
    with ServidorCDPLocal() as servidor:
        servidor.omitir_dom_content_loaded = True
        with PaginaCDP.conectar(servidor.ws_url) as pagina, pytest.raises(TimeoutCDP, match="domcontentloaded"):
            pagina.navegar("https://exemplo.jus.br/lento", timeout=0.05)


def test_navegar_janela_fechada_durante_espera_levanta_janela_fechada():
    def ao_comando(ws, cmd):
        if cmd["method"] == "Page.navigate":
            ws.send(json.dumps({"id": cmd["id"], "result": {"frameId": "main", "loaderId": "l1"}}))
            ws.close()
            return True
        return False

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        with pytest.raises(JanelaFechadaCDP):
            pagina.navegar("https://exemplo.jus.br/fechou", timeout=1.0)
        assert pagina.fechada


def test_rastreia_url_apenas_do_frame_principal_inclusive_spa():
    def ao_comando(ws, cmd):
        if cmd["method"] == "Disparar.frames":
            ws.send(json.dumps({"method": "Page.frameNavigated", "params": {"frame": {"id": "main", "url": "https://a/"}}}))
            ws.send(
                json.dumps(
                    {
                        "method": "Page.frameNavigated",
                        "params": {"frame": {"id": "filho", "parentId": "main", "url": "https://iframe/"}},
                    }
                )
            )
            ws.send(json.dumps({"method": "Page.navigatedWithinDocument", "params": {"frameId": "filho", "url": "https://iframe/#x"}}))
            ws.send(json.dumps({"method": "Page.navigatedWithinDocument", "params": {"frameId": "main", "url": "https://a/home"}}))
            ws.send(json.dumps({"id": cmd["id"], "result": {}}))
            return True
        return False

    with ServidorCDPLocal(ao_comando=ao_comando) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        pagina.enviar("Disparar.frames")
        assert pagina.url == "https://a/home"


def test_corpo_da_resposta_le_texto_base64_e_nao_texto():
    bruto = '{"access_token": "abc"}'
    with ServidorCDPLocal() as servidor:
        servidor.corpos["r-texto"] = {"body": bruto, "base64Encoded": False}
        servidor.corpos["r-b64"] = {"body": base64.b64encode(bruto.encode()).decode(), "base64Encoded": True}
        servidor.corpos["r-invalido"] = {"body": 123, "base64Encoded": False}
        with PaginaCDP.conectar(servidor.ws_url) as pagina:
            assert pagina.corpo_da_resposta("r-texto") == bruto.encode("utf-8")
            assert pagina.corpo_da_resposta("r-b64") == bruto.encode("utf-8")
            assert pagina.corpo_da_resposta("r-invalido") == b""


def test_aguardar_acorda_com_rajada_de_eventos_e_detecta_fechamento():
    pronto = threading.Event()
    recebidos: list[str] = []

    def ao_conectar(ws):
        def enviar():
            pronto.wait(2)
            ws.send("nao e json")
            ws.send(json.dumps({"method": "Ev.1", "params": {"n": 1}}))
            ws.send(json.dumps({"method": "Ev.2", "params": {"n": 2}}))

        threading.Thread(target=enviar, daemon=True).start()

    with ServidorCDPLocal(ao_conectar=ao_conectar) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        pagina.on("Ev.1", lambda p: recebidos.append(f"1:{p['n']}"))
        pagina.on("Ev.2", lambda p: recebidos.append(f"2:{p['n']}"))
        # Sem eventos ainda: volta no prazo sem erro.
        pagina.aguardar(0.02)
        assert recebidos == []
        pronto.set()
        pagina.aguardar(1.0)
        if len(recebidos) < 2:
            pagina.aguardar(1.0)
        assert recebidos == ["1:1", "2:2"]
        pagina.fechar()
        with pytest.raises(JanelaFechadaCDP):
            pagina.aguardar(0.05)


def test_aguardar_detecta_inspector_detached():
    def ao_conectar(ws):
        ws.send(json.dumps({"method": "Inspector.detached", "params": {"reason": "target_closed"}}))

    with ServidorCDPLocal(ao_conectar=ao_conectar) as servidor, PaginaCDP.conectar(servidor.ws_url) as pagina:
        with pytest.raises(JanelaFechadaCDP):
            pagina.aguardar(1.0)
        assert pagina.fechada


def test_enviar_erro_de_socket_na_escrita_vira_janela_fechada():
    class _WsQuebrado:
        def send(self, _dados: str) -> None:
            raise OSError("broken pipe")

        def close(self) -> None:
            pass

    pagina = PaginaCDP(cast(Any, _WsQuebrado()))
    with pytest.raises(JanelaFechadaCDP):
        pagina.enviar("Page.enable")
    assert pagina.fechada
