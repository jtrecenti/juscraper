"""O Chrome falso dos testes do gerador de tokens: um servidor CDP local no lugar da porta de depuração.

O cliente é o de verdade (:mod:`juscraper.core.cdp`), ligado por WebSocket ao
:class:`~tests._cdp_falso.ServidorCDPLocal`; só o processo do navegador e o
JavaScript da página são de mentira.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
from pathlib import Path
from typing import Any, cast

import pytest
from websockets.sync.server import ServerConnection

from juscraper.core import cdp, token_no_navegador
from juscraper.core.navegador import SessaoDoNavegador
from tests._cdp_falso import ServidorCDPLocal
from tests._helpers import ProcessoDoNavegadorFalso


class ErroNaPaginaFalsa(Exception):
    """O ``Error`` que o JavaScript do token levanta na página falsa (``new Error("prazo esgotado")``)."""


class JanelaFechadaFalsa(Exception):
    """A janela que fecha enquanto o token é pedido: o servidor derruba a conexão."""


# As formas do ``Runtime.evaluate`` que ``_Chrome`` manda: a espera por ``pronto``, o título, o preparo (sem
# argumento) e o pedido do token (com o prazo).
_ESPERA = re.compile(r"\(\(\) => Boolean\(\((?P<js>.*)\)\(\)\)\)\(\)", re.DOTALL)
_TITULO = "(() => document.title)()"
_SEM_ARGUMENTO = re.compile(r"\((?P<js>.*)\)\(\)", re.DOTALL)


class PaginaFalsa:
    """A aba do Chrome: guarda as URLs, os scripts sem argumento e as threads; devolve ``tokens`` na ordem.

    Em ``tokens``, :class:`ErroNaPaginaFalsa` vira a exceção do JavaScript,
    :class:`JanelaFechadaFalsa` derruba a conexão, e o ``KeyboardInterrupt``
    sobe da espera pelo token.
    """

    def __init__(self, tokens: list[Any], titulo: str = "Portal") -> None:
        self.tokens = list(tokens)
        self.titulo = titulo
        self.urls: list[str] = []
        self.esperas: list[str] = []
        self.scripts: list[str] = []
        self.threads: set[str] = set()
        self.comandos: list[str] = []

    def ao_comando(self, ws: ServerConnection, cmd: dict[str, Any]) -> bool:
        """Responde ao ``Runtime.evaluate``; o resto fica com o servidor local."""
        if cmd["method"] == "Page.navigate":
            self.urls.append(cmd["params"]["url"])
        if cmd["method"] != "Runtime.evaluate":
            return False
        try:
            resultado = {"result": {"value": self._avaliar(cmd["params"]["expression"])}}
        except ErroNaPaginaFalsa as exc:
            excecao = {"description": f"Error: {exc}\n    at <anonymous>:1:1"}
            resultado = {"result": {}, "exceptionDetails": {"text": "Uncaught (in promise)", "exception": excecao}}
        except JanelaFechadaFalsa:
            ws.close()
            return True
        ws.send(json.dumps({"id": cmd["id"], "result": resultado}))
        return True

    def _avaliar(self, expressao: str) -> Any:
        if expressao == _TITULO:
            return self.titulo
        if espera := _ESPERA.fullmatch(expressao):
            self.esperas.append(espera["js"])
            return True
        if preparo := _SEM_ARGUMENTO.fullmatch(expressao):
            self.scripts.append(preparo["js"])
            return None
        token = self.tokens.pop(0)
        if isinstance(token, Exception):
            raise token
        return token

    def antes_de_enviar(self, metodo: str, params: dict[str, Any] | None) -> None:
        """Anota o comando e a thread do cliente, e solta nela o ``KeyboardInterrupt`` da vez."""
        self.threads.add(threading.current_thread().name)
        self.comandos.append(metodo)
        pede_token = metodo == "Runtime.evaluate" and not (params or {})["expression"].endswith(")()")
        if pede_token and self.tokens and isinstance(self.tokens[0], KeyboardInterrupt):
            raise self.tokens.pop(0)


def montar_chrome(
    request: pytest.FixtureRequest, mocker: Any, tokens: list[Any], **kwargs: Any
) -> dict[str, Any]:
    """Troca o Chrome pelo servidor CDP local, com a :class:`PaginaFalsa` de ``tokens``, até o fim do teste.

    Returns:
        ``page``, ``processo`` (o do último Chrome aberto), ``localizar`` e
        ``abrir`` (os mocks) e ``fechado``, o ``threading.Event`` do navegador
        encerrado.
    """
    page = PaginaFalsa(tokens, **kwargs)
    servidor = ServidorCDPLocal(ao_comando=page.ao_comando)
    servidor.__enter__()
    request.addfinalizer(lambda: servidor.__exit__(None, None, None))
    fechado = threading.Event()
    estado: dict[str, Any] = {"page": page, "fechado": fechado}

    def abrir(_executavel: str, _perfil: Path, sessao: SessaoDoNavegador) -> tuple[ProcessoDoNavegadorFalso, int]:
        processo = ProcessoDoNavegadorFalso()
        estado["processo"] = processo
        sessao.processo = cast("subprocess.Popen[bytes]", processo)
        return processo, servidor.porta_http

    def encerrar(processo: ProcessoDoNavegadorFalso) -> None:
        processo.terminate()
        fechado.set()

    enviar = cdp.PaginaCDP.enviar

    def anotar(self: cdp.PaginaCDP, metodo: str, params: dict[str, Any] | None = None, **opcoes: Any) -> dict[str, Any]:
        page.antes_de_enviar(metodo, params)
        return enviar(self, metodo, params, **opcoes)

    mocker.patch.object(cdp.PaginaCDP, "enviar", anotar)
    estado["localizar"] = mocker.patch.object(
        token_no_navegador, "localizar_navegador", return_value="/usr/bin/google-chrome"
    )
    estado["abrir"] = mocker.patch.object(cdp, "abrir_navegador", side_effect=abrir)
    mocker.patch.object(cdp, "encerrar_navegador", side_effect=encerrar)
    return estado
