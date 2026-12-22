"""Integração do ``cpopg`` do TJAC (teste comum em ``tests/_cpopg_integracao.py``)."""
import pytest

from tests._cpopg_integracao import CpopgComumEsaj
from tests.fixtures.capture.tjac import CPOPG_CNJ

pytestmark = pytest.mark.integration


class TestCpopgTJAC(CpopgComumEsaj):
    sigla = "tjac"
    cnj = CPOPG_CNJ
