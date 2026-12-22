"""Integração do ``cpopg`` do TJMS (teste comum em ``tests/_cpopg_integracao.py``).

Pede o Chrome da máquina, pelo extra ``navegador``, para o reCAPTCHA da busca.
"""
import asyncio
import sys
import warnings
from collections.abc import Iterator

import pytest

from tests._cpopg_integracao import CpopgComumEsaj
from tests.fixtures.capture.tjms import CPOPG_CNJ

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def laco_que_abre_subprocessos() -> Iterator[None]:
    """No Windows, o laço padrão do asyncio, que o Playwright usa para abrir o driver dele.

    O plugin ``nbmake`` troca, para o pytest inteiro, o laço do Windows pelo
    ``WindowsSelectorEventLoop``, que não abre subprocessos: o Playwright
    levanta ``NotImplementedError``. Fora do pytest, o padrão é o
    ``ProactorEventLoop``, que abre.
    """
    # Um bloco por plataforma: o mypy de cada uma pula o bloco da outra sem acusar código inalcançável.
    if sys.platform == "win32":
        with warnings.catch_warnings():
            # A troca de política do asyncio é obsoleta no Python 3.14, mas é a do nbmake.
            warnings.simplefilter("ignore", DeprecationWarning)
            anterior = asyncio.get_event_loop_policy()
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        try:
            yield
        finally:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                asyncio.set_event_loop_policy(anterior)
    else:
        yield


class TestCpopgTJMS(CpopgComumEsaj):
    sigla = "tjms"
    cnj = CPOPG_CNJ
