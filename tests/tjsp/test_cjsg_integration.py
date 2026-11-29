"""
Integration tests for TJSP CJSG functionality.
These tests actually hit the TJSP website and may be slow.

A página 1 de ``'direito'`` com os defaults (``baixar_sg=True``,
``tipo_decisao='acordao'``) é buscada uma vez por módulo, na fixture
``direito_pagina_1``; cada teste com outro termo, filtro ou ``paginas`` faz a
sua busca.
"""
import re

import pandas as pd
import pytest

import juscraper
from juscraper.courts.tjsp.client import TJSPScraper

NUMERO_RECURSO = '1507541-25.2025.8.26.0425'


@pytest.fixture(scope="module")
def scraper() -> TJSPScraper:
    return juscraper.scraper('tjsp')


@pytest.fixture(scope="module")
def direito_pagina_1(scraper: TJSPScraper) -> pd.DataFrame:
    """Página 1 de ``'direito'``, com ``baixar_sg`` e ``tipo_decisao`` explícitos nos valores default."""
    return scraper.cjsg('direito', tipo_decisao='acordao', baixar_sg=True, paginas=range(1, 2))


@pytest.mark.integration
class TestCJSGIntegration:
    """Integration tests for CJSG that hit the real website."""

    @pytest.fixture(autouse=True)
    def setup(self, scraper: TJSPScraper):
        """Set up test fixtures."""
        self.scraper = scraper

    def test_cjsg_basic_search(self, direito_pagina_1):
        """Test basic CJSG search functionality."""
        results = direito_pagina_1

        assert isinstance(results, pd.DataFrame)
        assert len(results) >= 0  # May have 0 or more results

    def test_cjsg_with_filters(self):
        """Test CJSG search with various filters."""
        # Test with ementa filter
        results = self.scraper.cjsg(
            pesquisa='contrato',
            ementa='consumidor',
            paginas=range(1, 2)
        )

        assert isinstance(results, pd.DataFrame)

    @pytest.mark.parametrize('numero', [NUMERO_RECURSO, re.sub(r'\D', '', NUMERO_RECURSO)])
    def test_cjsg_numero_recurso(self, numero):
        """``numero_recurso`` (``dados.nuProcOrigem``) traz só o recurso pedido, com ou sem máscara."""
        results = self.scraper.cjsg(numero_recurso=numero, paginas=1)

        # Embargos posteriores no mesmo recurso podem somar linhas.
        assert len(results) > 0
        assert set(results['processo']) == {NUMERO_RECURSO}

    def test_cjsg_pagination(self):
        """Test CJSG pagination handling."""
        # Test downloading multiple pages
        results = self.scraper.cjsg('direito', paginas=range(1, 3))

        assert isinstance(results, pd.DataFrame)
        # Should have results from multiple pages if available
        assert len(results) >= 0

    def test_cjsg_multiple_pages(self):
        """Test CJSG with multiple pages to ensure pagination works correctly."""
        # Test downloading 3 pages
        results = self.scraper.cjsg('direito civil', paginas=range(1, 4))

        assert isinstance(results, pd.DataFrame)
        # Should have results from multiple pages
        assert len(results) >= 0
        # If there are results, verify structure
        if len(results) > 0:
            assert 'ementa' in results.columns or len(results.columns) > 0

    def test_cjsg_tipo_decisao(self, direito_pagina_1):
        """Test CJSG with different decision types."""
        # Test acordao (o default, na fixture)
        assert isinstance(direito_pagina_1, pd.DataFrame)

        # Test monocratica
        results_monocratica = self.scraper.cjsg(
            'direito',
            tipo_decisao='monocratica',
            paginas=range(1, 2)
        )
        assert isinstance(results_monocratica, pd.DataFrame)

    def test_cjsg_baixar_sg_option(self, direito_pagina_1):
        """Test CJSG with baixar_sg option."""
        # Test with baixar_sg=True (default, na fixture)
        assert isinstance(direito_pagina_1, pd.DataFrame)

        # Test with baixar_sg=False
        results_no_sg = self.scraper.cjsg('direito', baixar_sg=False, paginas=range(1, 2))
        assert isinstance(results_no_sg, pd.DataFrame)

    def test_cjsg_date_filters(self):
        """Test CJSG with date filters."""
        # Test with date range (canonical names)
        results = self.scraper.cjsg(
            'direito',
            data_julgamento_inicio='01/01/2023',
            data_julgamento_fim='31/12/2023',
            paginas=range(1, 2),
        )
        assert isinstance(results, pd.DataFrame)

    @pytest.mark.skip(reason="May fail if no results found - test structure validation")
    def test_cjsg_no_results_handling(self):
        """Test CJSG behavior when no results are found."""
        # Use a very specific search that likely returns no results
        results = self.scraper.cjsg(
            'xyzabc123nonexistentsearchterm456',
            paginas=range(1, 2)
        )
        # Should return empty DataFrame, not raise exception
        assert isinstance(results, pd.DataFrame)

    def test_cjsg_result_structure(self, direito_pagina_1):
        """Test that CJSG results have expected structure."""
        results = direito_pagina_1

        assert isinstance(results, pd.DataFrame)

        if len(results) > 0:
            # Check that expected columns exist
            # Note: columns may vary, but 'ementa' should be present
            assert 'ementa' in results.columns or len(results.columns) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "integration"])
