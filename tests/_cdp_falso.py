"""Servidor CDP local (HTTP ``/json/*`` + WebSocket real em ``127.0.0.1``) para testes offline.

Usado por ``tests/core/test_cdp.py`` e ``tests/pdpj_sso/test_login.py`` para
exercitar o cliente CDP de verdade com ``websockets``, sem navegador nem rede externa.
"""
from __future__ import annotations

import json
import threading
from collections.abc import Callable
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType
from typing import Any, Self

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import ServerConnection, serve

RespostaHTTP = tuple[int, bytes]
HandlerComando = Callable[[ServerConnection, dict[str, Any]], bool]


class ServidorCDPLocal:
    """Servidor HTTP + WebSocket em loopback que simula a porta de depuração do Chrome."""

    def __init__(
        self,
        *,
        respostas_list: list[RespostaHTTP] | None = None,
        respostas_new: list[RespostaHTTP] | None = None,
        alvos_iniciais: list[dict[str, Any]] | None = None,
        ao_comando: HandlerComando | None = None,
        ao_conectar: Callable[[ServerConnection], None] | None = None,
    ) -> None:
        self._respostas_list = list(respostas_list or [])
        self._respostas_new = list(respostas_new or [])
        self._alvos_iniciais = alvos_iniciais
        self._ao_comando = ao_comando
        self._ao_conectar = ao_conectar
        self.comandos: list[dict[str, Any]] = []
        self.pedidos_http: list[tuple[str, str]] = []
        self.abas_criadas = 0
        self.corpos: dict[str, dict[str, Any]] = {}
        self.erros_corpo: dict[str, dict[str, Any]] = {}
        self.erro_navegacao: str | None = None
        self.omitir_dom_content_loaded = False
        self.omitir_loader_id = False
        self.porta_http = 0
        self.porta_ws = 0
        self._http: ThreadingHTTPServer | None = None
        self._ws_server: Any = None
        self._pilha = ExitStack()
        self._threads: list[threading.Thread] = []

    @property
    def ws_url(self) -> str:
        return f"ws://127.0.0.1:{self.porta_ws}/devtools/page/page-1"

    def __enter__(self) -> Self:
        servidor_cdp = self

        def atender_ws(ws: ServerConnection) -> None:
            if servidor_cdp._ao_conectar is not None:
                servidor_cdp._ao_conectar(ws)
            try:
                for bruto in ws:
                    cmd = json.loads(bruto)
                    servidor_cdp.comandos.append(cmd)
                    if servidor_cdp._ao_comando is not None and servidor_cdp._ao_comando(ws, cmd):
                        continue
                    servidor_cdp._responder_padrao(ws, cmd)
            except (ConnectionClosed, OSError):
                pass

        self._ws_server = self._pilha.enter_context(serve(atender_ws, "127.0.0.1", 0))
        self.porta_ws = self._ws_server.socket.getsockname()[1]
        ws_thread = threading.Thread(target=self._ws_server.serve_forever, name="cdp-ws-teste", daemon=True)
        ws_thread.start()

        class _HandlerHTTP(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                servidor_cdp.pedidos_http.append(("GET", self.path))
                if servidor_cdp._respostas_list:
                    status, corpo = servidor_cdp._respostas_list.pop(0)
                else:
                    alvos = (
                        servidor_cdp._alvos_iniciais
                        if servidor_cdp._alvos_iniciais is not None
                        else [
                            {
                                "id": "page-1",
                                "type": "page",
                                "url": "about:blank",
                                "webSocketDebuggerUrl": servidor_cdp.ws_url,
                            }
                        ]
                    )
                    status, corpo = 200, json.dumps(alvos).encode("utf-8")
                self._enviar(status, corpo)

            def do_PUT(self) -> None:
                servidor_cdp.pedidos_http.append(("PUT", self.path))
                servidor_cdp.abas_criadas += 1
                if servidor_cdp._respostas_new:
                    status, corpo = servidor_cdp._respostas_new.pop(0)
                else:
                    alvo = {
                        "id": f"page-nova-{servidor_cdp.abas_criadas}",
                        "type": "page",
                        "url": "about:blank",
                        "webSocketDebuggerUrl": servidor_cdp.ws_url,
                    }
                    status, corpo = 200, json.dumps(alvo).encode("utf-8")
                self._enviar(status, corpo)

            def _enviar(self, status: int, corpo: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *_args: object) -> None:
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerHTTP)
        self._http.daemon_threads = True
        self.porta_http = self._http.server_address[1]
        http_thread = threading.Thread(
            target=self._http.serve_forever, kwargs={"poll_interval": 0.02}, name="cdp-http-teste", daemon=True
        )
        http_thread.start()
        self._threads = [ws_thread, http_thread]
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, erro: BaseException | None, rastro: TracebackType | None
    ) -> None:
        if self._http is not None:
            self._http.shutdown()
            self._http.server_close()
        if self._ws_server is not None:
            self._ws_server.shutdown()
        self._pilha.close()
        for thread in self._threads:
            thread.join(timeout=5)

    def _responder_padrao(self, ws: ServerConnection, cmd: dict[str, Any]) -> None:
        cmd_id = cmd["id"]
        metodo = cmd["method"]
        params = cmd.get("params") or {}
        if metodo == "Page.navigate":
            if self.erro_navegacao is not None:
                ws.send(json.dumps({"id": cmd_id, "result": {"frameId": "main", "errorText": self.erro_navegacao}}))
                return
            resultado: dict[str, Any] = {"frameId": "main"}
            if not self.omitir_loader_id:
                resultado["loaderId"] = "loader-1"
            ws.send(json.dumps({"id": cmd_id, "result": resultado}))
            url = params.get("url", "")
            ws.send(json.dumps({"method": "Page.frameNavigated", "params": {"frame": {"id": "main", "url": url}}}))
            if not self.omitir_loader_id and not self.omitir_dom_content_loaded:
                ws.send(json.dumps({"method": "Page.domContentEventFired", "params": {"timestamp": 1.0}}))
            return
        if metodo == "Network.getResponseBody":
            req_id = params.get("requestId", "")
            if req_id in self.erros_corpo:
                ws.send(json.dumps({"id": cmd_id, "error": self.erros_corpo[req_id]}))
                return
            if req_id in self.corpos:
                ws.send(json.dumps({"id": cmd_id, "result": self.corpos[req_id]}))
                return
            ws.send(
                json.dumps(
                    {
                        "id": cmd_id,
                        "error": {"code": -32000, "message": "No resource with given identifier found"},
                    }
                )
            )
            return
        ws.send(json.dumps({"id": cmd_id, "result": {}}))
