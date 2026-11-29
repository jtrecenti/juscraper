"""Integration tests for the TJPA scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

from juscraper.courts.tjpa.client import TJPAScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPA(CJSGComum[TJPAScraper]):
    """Tests for cjsg of TJPA."""

    sigla = "tjpa"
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
