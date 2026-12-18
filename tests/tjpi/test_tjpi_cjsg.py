"""Integration tests for the TJPI scraper."""
import pytest

from juscraper.courts.tjpi.client import TJPIScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPI(CJSGComum):
    """Tests for cjsg of TJPI."""

    raspador = TJPIScraper
    colunas_minimas = ("processo", "ementa")

    def test_filtro_tipo(self, scraper: TJPIScraper) -> None:
        """``tipo`` com o valor do formulário traz só esse tipo ("Decisao Terminativa", sem acento, dava 0)."""
        df = scraper.cjsg(
            "dano moral",
            tipo="Decisão Terminativa",
            data_julgamento_inicio="2025-03-01",
            data_julgamento_fim="2025-03-31",
            paginas=1,
        )
        assert len(df) > 0
        assert all(tipo.startswith("Decisão Terminativa") for tipo in df["tipo"])
