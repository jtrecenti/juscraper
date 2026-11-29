"""Integration tests for the TJAL CJSG scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

from juscraper.courts.tjal.client import TJALScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAL(CJSGComumEsaj[TJALScraper]):
    """Tests for TJAL cjsg (jurisprudence)."""

    sigla = "tjal"
    colunas_minimas = ("ementa", "processo")

    def test_filtro_data(self, scraper: TJALScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="30/06/2024",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
