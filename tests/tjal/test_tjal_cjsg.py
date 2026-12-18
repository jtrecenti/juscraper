"""Integration tests for the TJAL CJSG scraper."""
import pytest

from juscraper.courts._esaj.base import EsajSearchScraper
from juscraper.courts.tjal.client import TJALScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAL(CJSGComumEsaj):
    """Tests for TJAL cjsg (jurisprudence)."""

    raspador = TJALScraper
    colunas_minimas = ("ementa", "processo")
    # Uma comarca só: a segunda fica para quando o portal voltar (#1130).
    comarcas = ((3, "Anadia"),)

    # Os ids de pessoa ainda não foram conferidos: o portal do TJAL ficou fora
    # do ar (503 e tempo esgotado) de 17 a 18/12/2026.
    _SEM_IDS = pytest.mark.skip(reason="ids de relator e juiz prolator do TJAL a conferir ao vivo")

    @_SEM_IDS
    def test_filtro_relator(self, scraper: EsajSearchScraper) -> None:
        """Sem ids conferidos."""

    @_SEM_IDS
    def test_filtro_juiz_prolator(self, scraper: EsajSearchScraper) -> None:
        """Sem ids conferidos."""

    @_SEM_IDS
    def test_listas_de_pessoas(self, scraper: EsajSearchScraper) -> None:
        """Sem ids conferidos."""
