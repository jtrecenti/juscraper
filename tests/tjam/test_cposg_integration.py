"""Integração do ``cposg`` do TJAM (teste comum em ``tests/_cposg_integracao.py``)."""
import pytest

from tests._cposg_integracao import CposgComumEsaj
from tests._esaj._cposg_familia_contract import PROCESSOS
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio

pytestmark = pytest.mark.integration


class TestCposgTJAM(CposgComumEsaj):
    sigla = "tjam"
    cnj = PROCESSOS["tjam"].cnj
    cnj_inexistente = cnj_ficticio(9999999, 2024, "04", "0001")
