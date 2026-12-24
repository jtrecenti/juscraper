"""O laço do asyncio que ``tests/conftest.py`` devolve no Windows (``_laco_que_abre_subprocessos``)."""
import asyncio
import sys

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="a troca do laço do asyncio pelo nbmake só acontece no Windows")
def test_laco_do_asyncio_abre_o_driver_do_playwright():
    """No ``WindowsSelectorEventLoop`` que o nbmake põe (também a cada sessão ``pytester``), o Playwright não abre."""
    laco = asyncio.new_event_loop()
    try:
        assert type(laco).__name__ == "ProactorEventLoop"
    finally:
        laco.close()
