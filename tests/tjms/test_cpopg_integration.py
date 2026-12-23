"""Integração do ``cpopg`` do TJMS (teste comum em ``tests/_cpopg_integracao.py``).

O ``cpopg`` do TJMS abre o Chrome da máquina para o reCAPTCHA: precisa de
rede, de tela e do extra ``navegador``.
"""
import os
import sys

import pytest

from tests._cpopg_integracao import CpopgComumEsaj
from tests.fixtures.capture.tjms import CPOPG_CNJ

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
        reason="o cpopg do TJMS abre uma janela do Chrome, e esta máquina não tem tela",
    ),
]


@pytest.fixture(autouse=True)
def _playwright():
    pytest.importorskip("playwright", reason="o cpopg do TJMS precisa do extra navegador")


class TestCpopgTJMS(CpopgComumEsaj):
    sigla = "tjms"
    cnj = CPOPG_CNJ
