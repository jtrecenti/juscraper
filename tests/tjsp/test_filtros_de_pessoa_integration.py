"""Integração dos filtros de pessoa do TJSP: ``relator`` e ``juiz_prolator`` no ``cjsg``, ``relator`` no ``cjpg``.

Os ids saem de ``listar_relatores()`` e ``listar_juizes_prolatores()``
(``listar_relatores(grau="1")`` no ``cjpg``), conferidos em 17/12/2026.
"""
import pytest

from juscraper.courts.tjsp.client import TJSPScraper
from tests._cjsg_integracao import FiltrosDePessoaEsaj, conferir_relator_do_cjpg


@pytest.mark.integration
class TestFiltrosDePessoaCJSGTJSP(FiltrosDePessoaEsaj):
    relatores = (("14563", "Carlos Alberto de Salles"), ("10145", "Alexandre Lazzarini"))
    juiz_prolator = ("16575", "FELIPE ROQUE CAVASSO")

    @pytest.fixture
    def scraper(self, tjsp: TJSPScraper) -> TJSPScraper:
        return tjsp


@pytest.mark.integration
def test_relator_do_cjpg(tjsp: TJSPScraper) -> None:
    conferir_relator_do_cjpg(
        tjsp,
        (("49342", "Priscilla Miwa Kumode"), ("6963", "SILVANA CRISTINA BONIFACIO SOUZA")),
        "10/03/2025",
        "11/03/2025",
    )
