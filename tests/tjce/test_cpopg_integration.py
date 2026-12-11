"""Integração do ``cpopg`` do TJCE (teste comum em ``tests/_cpopg_integracao.py``)."""
import pytest

from tests._cpopg_integracao import CpopgComumEsaj
from tests.fixtures.capture.tjce import CPOPG_CNJ

pytestmark = pytest.mark.integration


class TestCpopgTJCE(CpopgComumEsaj):
    sigla = "tjce"
    cnj = CPOPG_CNJ
