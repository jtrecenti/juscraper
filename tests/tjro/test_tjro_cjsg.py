"""Integration tests for the TJRO scraper.

O firewall do TJRO bloqueia por alguns minutos o IP que faz muitos pedidos
seguidos. O marker ``anti_bot`` converte esse bloqueio, que depende do IP e do
que ele pediu antes, em xfail; qualquer outra falha continua vermelha.
"""
import pytest

from juscraper.courts.tjro.client import TJROScraper
from tests._cjsg_integracao import CJSGComum

pytestmark = pytest.mark.anti_bot


@pytest.mark.integration
class TestCJSGTJRO(CJSGComum):
    """Tests for cjsg of TJRO."""

    raspador = TJROScraper
    colunas_minimas = ("processo", "ementa", "relator")
