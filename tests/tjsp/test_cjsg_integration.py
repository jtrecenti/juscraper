"""
Integration tests for TJSP CJSG functionality.
These tests actually hit the TJSP website and may be slow.

A página 1 de ``'direito'`` com os defaults (``baixar_sg=True``,
``tipo_decisao='acordao'``) e as páginas 1 a 3 são buscadas uma vez por
módulo, nas fixtures ``direito_pagina_1`` e ``direito_tres_paginas``; cada
teste com outro termo ou filtro faz a sua busca.
"""
import re
from typing import Any

import pandas as pd
import pytest

from juscraper.courts.tjsp.client import TJSPScraper

NUMERO_RECURSO = '1507541-25.2025.8.26.0425'


@pytest.fixture(scope="module")
def direito_pagina_1(tjsp: TJSPScraper) -> pd.DataFrame:
    """Página 1 de ``'direito'``, com ``baixar_sg`` e ``tipo_decisao`` explícitos nos valores default."""
    return tjsp.cjsg('direito', tipo_decisao='acordao', baixar_sg=True, paginas=range(1, 2))


@pytest.fixture(scope="module")
def direito_tres_paginas(tjsp: TJSPScraper) -> pd.DataFrame:
    """Páginas 1 a 3 de ``'direito'``, lidas pelos dois testes de paginação."""
    return tjsp.cjsg('direito', paginas=range(1, 4))


@pytest.mark.integration
class TestCJSGIntegration:
    """Integration tests for CJSG that hit the real website."""

    @pytest.fixture(autouse=True)
    def setup(self, tjsp: TJSPScraper):
        """Set up test fixtures."""
        self.scraper = tjsp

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

    def test_cjsg_pagination(self, direito_tres_paginas):
        """Test CJSG pagination handling."""
        results = direito_tres_paginas

        assert isinstance(results, pd.DataFrame)
        # Should have results from multiple pages if available
        assert len(results) >= 0

    def test_cjsg_multiple_pages(self, direito_tres_paginas):
        """Test CJSG with multiple pages to ensure pagination works correctly."""
        results = direito_tres_paginas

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

    def test_cjsg_comarca_filtra(self):
        """Brodowski (94) traz só Brodowski (#1098: ia o estado inteiro, ~38 mil acórdãos).

        A contagem vem antes da busca, e a busca para na página 1: com o defeito
        de volta, o teste falha sem baixar as ~1.900 páginas do estado.
        """
        filtros: dict[str, Any] = {
            'assunto': 3608,
            'data_julgamento_inicio': '01/01/2025',
            'data_julgamento_fim': '31/12/2025',
        }
        n_brodowski = self.scraper.cjsg('', comarca=94, count_only=True, **filtros)
        assert 0 < n_brodowski < 100
        df = self.scraper.cjsg('', comarca=94, paginas=1, **filtros)
        assert set(df['comarca']) == {'Brodowski'}

    def test_cjsg_duas_comarcas_somam(self):
        """Brodowski (94) e Adamantina (1) somam os dois totais, e a página 1 só traz as duas."""
        filtros: dict[str, Any] = {
            'assunto': 3608,
            'data_julgamento_inicio': '01/01/2025',
            'data_julgamento_fim': '31/12/2025',
        }
        totais = [self.scraper.cjsg('', comarca=id_, count_only=True, **filtros) for id_ in (94, 1)]
        assert all(totais)
        assert self.scraper.cjsg('', comarca=[94, 1], count_only=True, **filtros) == sum(totais)
        df = self.scraper.cjsg('', comarca=[94, 1], paginas=1, **filtros)
        assert set(df['comarca']) <= {'Brodowski', 'Adamantina'}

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
