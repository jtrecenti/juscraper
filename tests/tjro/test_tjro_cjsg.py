"""Integration tests for the TJRO scraper."""
import pytest

from juscraper.courts.tjro.client import TJROScraper
from juscraper.utils.cnj import clean_cnj
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJRO(CJSGComum):
    """Tests for cjsg of TJRO."""

    raspador = TJROScraper
    colunas_minimas = ("processo", "ementa", "relator")

    def test_filtro_numero_processo_com_mascara(self, scraper: TJROScraper) -> None:
        """O número com a máscara traz o processo (o índice guarda só os dígitos; antes, 0 resultados)."""
        df = scraper.cjsg("dano moral", numero_processo="7003840-67.2024.8.22.0001", paginas=1)
        assert len(df) > 0
        assert {clean_cnj(p) for p in df["processo"]} == {"70038406720248220001"}
