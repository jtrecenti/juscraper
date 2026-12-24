"""Integração do ``cpopg`` do TJAL (teste comum em ``tests/_cpopg_integracao.py``)."""
import pytest

from tests._cpopg_integracao import CpopgComumEsaj
from tests.fixtures.capture.tjal import CPOPG_CNJ

pytestmark = pytest.mark.integration


class TestCpopgTJAL(CpopgComumEsaj):
    sigla = "tjal"
    cnj = CPOPG_CNJ
