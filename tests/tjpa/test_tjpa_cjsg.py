"""Integration tests for the TJPA scraper."""
import pandas as pd
import pytest

from juscraper.courts.tjpa.client import TJPAScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPA(CJSGComum):
    """Tests for cjsg of TJPA."""

    raspador = TJPAScraper
    colunas_minimas = ("processo", "ementa", "relator", "data_julgamento")

    def test_filtro_data(self, scraper: TJPAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-06-30",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
