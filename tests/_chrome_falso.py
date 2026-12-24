"""O Chrome e o Playwright falsos dos testes do gerador de tokens (:mod:`juscraper.core.token_no_navegador`)."""
from __future__ import annotations

import sys
import threading
import types
from contextlib import contextmanager
from typing import Any

import pytest

from juscraper.core import navegador as core_navegador
from juscraper.core import token_no_navegador
from tests._helpers import ProcessoDoNavegadorFalso


class ErroDoPlaywrightFalso(Exception):
    """O ``playwright.sync_api.Error`` do Playwright falso."""


class PaginaFalsa:
    """A aba do Chrome: guarda as URLs, os scripts sem argumento e as threads; devolve ``tokens`` na ordem."""

    def __init__(self, tokens: list[Any], titulo: str = "Portal") -> None:
        self.tokens = list(tokens)
        self.titulo = titulo
        self.urls: list[str] = []
        self.esperas: list[str] = []
        self.scripts: list[str] = []
        self.threads: set[str] = set()

    def goto(self, url: str, **_kwargs: Any) -> None:
        self.urls.append(url)

    def title(self) -> str:
        return self.titulo

    def wait_for_function(self, js: str, **_kwargs: Any) -> bool:
        self.esperas.append(js)
        return True

    def evaluate(self, js: str, *prazo: float) -> Any:
        """Com o prazo, o pedido do token; sem ele, o script de preparo, que só se registra."""
        self.threads.add(threading.current_thread().name)
        if not prazo:
            self.scripts.append(js)
            return None
        token = self.tokens.pop(0)
        if isinstance(token, BaseException):
            raise token
        return token


def montar_chrome(
    mocker: Any, monkeypatch: pytest.MonkeyPatch, tokens: list[Any], **kwargs: Any
) -> dict[str, Any]:
    """Troca o Chrome e o Playwright por falsos, com a :class:`PaginaFalsa` de ``tokens``.

    Returns:
        ``page``, ``processo``, ``localizar`` e ``abrir`` (os mocks) e
        ``fechado``, o ``threading.Event`` do navegador encerrado.
    """
    page = PaginaFalsa(tokens, **kwargs)
    processo = ProcessoDoNavegadorFalso()
    browser = types.SimpleNamespace(contexts=[types.SimpleNamespace(pages=[page])])

    @contextmanager
    def sync_playwright():
        yield types.SimpleNamespace(chromium=types.SimpleNamespace(connect_over_cdp=lambda _url: browser))

    sync_api = types.SimpleNamespace(sync_playwright=sync_playwright, Error=ErroDoPlaywrightFalso)
    monkeypatch.setitem(sys.modules, "playwright", types.SimpleNamespace(sync_api=sync_api))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    localizar = mocker.patch.object(token_no_navegador, "localizar_navegador", return_value="/usr/bin/google-chrome")
    abrir = mocker.patch.object(core_navegador, "abrir_navegador", return_value=(processo, 9222))
    fechado = threading.Event()

    def encerrar(p: ProcessoDoNavegadorFalso) -> None:
        p.terminate()
        fechado.set()

    mocker.patch.object(core_navegador, "encerrar_navegador", side_effect=encerrar)
    return {"page": page, "processo": processo, "localizar": localizar, "abrir": abrir, "fechado": fechado}
