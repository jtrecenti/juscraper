"""Integração do ``cpopg`` do TJAM (teste comum em ``tests/_cpopg_integracao.py``)."""
import pytest

from tests._cpopg_integracao import CpopgComumEsaj
from tests.fixtures.capture.tjam import CPOPG_CNJ

pytestmark = pytest.mark.integration


class TestCpopgTJAM(CpopgComumEsaj):
    sigla = "tjam"
    cnj = CPOPG_CNJ
