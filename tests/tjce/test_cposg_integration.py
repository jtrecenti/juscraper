"""Integração do ``cposg`` do TJCE (teste comum em ``tests/_cposg_integracao.py``)."""
import pytest

from tests._cposg_integracao import CposgComumEsaj
from tests.fixtures.capture.tjce import CPOPG_CNJ_INEXISTENTE, CPOSG_CNJ

pytestmark = pytest.mark.integration


class TestCposgTJCE(CposgComumEsaj):
    sigla = "tjce"
    cnj = CPOSG_CNJ
    cnj_inexistente = CPOPG_CNJ_INEXISTENTE
