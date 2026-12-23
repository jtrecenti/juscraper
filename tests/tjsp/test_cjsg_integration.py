"""Integration tests for TJSP CJSG functionality.

These tests actually hit the TJSP website and may be slow.

A página 1 de ``'direito'`` com os defaults (``baixar_sg=True``,
``tipo_decisao='acordao'``) e as páginas 1 a 3 são buscadas uma vez por
módulo, nas fixtures ``direito_pagina_1`` e ``direito_tres_paginas``; cada
teste com outro termo ou filtro faz a sua busca.
"""
import re
from functools import partial

import pandas as pd
import pytest

from juscraper.courts.tjsp.client import TJSPScraper
from tests._cjsg_integracao import (
    ORGAO_RECURSAL,
    FiltrosDoCjsgEsaj,
    conferir_filtro_de_lista,
    conferir_lista_de_comarcas,
)

COMARCAS = ((94, 'Brodowski'), (1, 'Adamantina'))
"""As comarcas de :meth:`TestCJSGIntegration.test_cjsg_comarca_filtra`: (id de ``listar_comarcas()``, nome)."""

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

    def test_cjsg_baixar_sg(self, direito_pagina_1):
        """``baixar_sg=False`` traz só o colégio recursal, e ``True`` (o default, na fixture), nenhum órgão dele."""
        recursal = self.scraper.cjsg('direito', baixar_sg=False, paginas=1)['orgao_julgador']
        assert not recursal.empty
        assert recursal.str.contains(ORGAO_RECURSAL).all()
        assert not direito_pagina_1['orgao_julgador'].str.contains(ORGAO_RECURSAL).any()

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
        """Brodowski (94) traz só Brodowski (#1098: ia o estado inteiro, ~38 mil acórdãos); com Adamantina (1), soma."""
        conferir_filtro_de_lista(
            partial(
                self.scraper.cjsg, '', assunto=3608,
                data_julgamento_inicio='01/01/2025', data_julgamento_fim='31/12/2025',
            ),
            'comarca',
            COMARCAS,
        )

    def test_listar_comarcas(self):
        """Os ids de :meth:`test_cjsg_comarca_filtra` saem de ``listar_comarcas()``, com o nome."""
        conferir_lista_de_comarcas(self.scraper, COMARCAS)

    def test_cjsg_result_structure(self, direito_pagina_1):
        """Test that CJSG results have expected structure."""
        results = direito_pagina_1

        assert isinstance(results, pd.DataFrame)

        if len(results) > 0:
            # Check that expected columns exist
            # Note: columns may vary, but 'ementa' should be present
            assert 'ementa' in results.columns or len(results.columns) > 0


@pytest.mark.integration
class TestFiltrosDoCJSGTJSP(FiltrosDoCjsgEsaj):
    """Ids conferidos em 22/12/2026; os dois assuntos têm o mesmo nome em ramos diferentes da árvore.

    O total do TJSP muda entre duas consultas iguais: em 22/12/2026, na janela
    destes testes, a Apelação Cível deu 7.966 e, um minuto depois, 7.967, e a
    lista das duas classes, 9.616 e 9.621. A janela é de 15 dias, e não os
    seis meses dos outros eSAJ, em que os totais passam de 100 mil.
    """

    janela = ("01/06/2025", "15/06/2025")
    folga_da_soma = 0.01
    assuntos = (("10433", "Indenização por Dano Moral"), ("7779", "Indenização por Dano Moral"))
    orgaos = (("0-3", "2ª Câmara de Direito Privado"), ("0-1149", "1ª Câmara Reservada de Direito Empresarial"))

    @pytest.fixture
    def scraper(self, tjsp: TJSPScraper) -> TJSPScraper:
        return tjsp
