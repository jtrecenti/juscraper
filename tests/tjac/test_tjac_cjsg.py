"""Integration tests for the TJAC CJSG scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
from unittest.mock import MagicMock

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjac.client import TJACScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAC(CJSGComumEsaj[TJACScraper]):
    """Tests for TJAC cjsg (jurisprudence)."""

    sigla = "tjac"
    colunas_minimas = ("ementa", "processo")

    def test_filtro_data(self, scraper: TJACScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="30/06/2024",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0


class TestCJSGTJACDateRangeValidation:
    """Pre-request date-range validation (#91). Unit-level, no network."""

    def _make_scraper(self):
        scraper = jus.scraper("tjac")
        scraper.session = MagicMock()
        return scraper

    def test_julgamento_over_limit_raises_before_request(self):
        scraper = self._make_scraper()
        with pytest.raises(ValueError, match="data_julgamento"):
            scraper.cjsg_download(
                pesquisa="direito",
                data_julgamento_inicio="01/01/2020",
                data_julgamento_fim="31/12/2021",
            )
        scraper.session.get.assert_not_called()
        scraper.session.post.assert_not_called()

    def test_publicacao_over_limit_raises_before_request(self):
        scraper = self._make_scraper()
        with pytest.raises(ValueError, match="data_publicacao"):
            scraper.cjsg_download(
                pesquisa="direito",
                data_publicacao_inicio="01/01/2020",
                data_publicacao_fim="31/12/2021",
            )
        scraper.session.get.assert_not_called()
        scraper.session.post.assert_not_called()
