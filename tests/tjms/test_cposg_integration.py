"""Integração do ``cposg`` do TJMS (teste comum em ``tests/_cposg_integracao.py``)."""
import pytest

from tests._cposg_integracao import CposgComumEsaj
from tests.fixtures.capture.tjms import CPOPG_CNJ_INEXISTENTE, CPOSG_CNJ

pytestmark = pytest.mark.integration


class TestCposgTJMS(CposgComumEsaj):
    sigla = "tjms"
    cnj = CPOSG_CNJ
    cnj_inexistente = CPOPG_CNJ_INEXISTENTE
