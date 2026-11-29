"""Integration tests for the TJAC CJSG scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
from unittest.mock import MagicMock

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjac.client import TJACScraper


@pytest.fixture(scope="module")
def scraper() -> TJACScraper:
    return jus.scraper("tjac")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJACScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJACScraper, tmp_path_factory):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3), diretorio=str(tmp_path_factory.mktemp("tjac")))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJACScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
class TestCJSGTJAC:
    """Tests for TJAC cjsg (jurisprudence)."""

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains minimum expected columns."""
        colunas_minimas = {"ementa", "processo"}
        assert colunas_minimas.issubset(set(pagina_1.columns))

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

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

    def test_download_e_parse(self, paginas_1_e_2):
        """Download + parse produces same result as cjsg."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: TJACScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)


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
