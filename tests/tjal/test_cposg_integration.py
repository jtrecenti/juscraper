"""Integração do ``cposg`` do TJAL (teste comum em ``tests/_cposg_integracao.py``)."""
import pytest

from tests._cposg_integracao import CposgComumEsaj
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio
from tests.fixtures.capture.tjal import CPOSG_CNJ

pytestmark = pytest.mark.integration


class TestCposgTJAL(CposgComumEsaj):
    sigla = "tjal"
    cnj = CPOSG_CNJ
    cnj_inexistente = cnj_ficticio(9999999, 2024, "02", "0001")
