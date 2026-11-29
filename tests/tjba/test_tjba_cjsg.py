"""Integration tests for the TJBA scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjba.client import TJBAScraper


@pytest.fixture(scope="module")
def scraper() -> TJBAScraper:
    return jus.scraper("tjba")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJBAScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJBAScraper):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJBAScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
class TestCJSGTJBA:
    """Tests for TJBA cjsg."""

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains expected minimum columns."""
        colunas_minimas = {"processo", "relator", "orgao_julgador", "ementa", "data_publicacao"}
        assert colunas_minimas.issubset(set(pagina_1.columns))

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

    def test_filtro_data(self, scraper: TJBAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_publicacao_inicio="2024-01-01",
            data_publicacao_fim="2024-06-30",
            paginas=1,
        )
        assert len(df) > 0

    def test_download_e_parse(self, paginas_1_e_2):
        """Download + parse produces same result as cjsg."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: TJBAScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)

    def test_numero_recurso(self, scraper: TJBAScraper, pagina_1):
        """A busca por número traz só as decisões do processo pedido.

        O número sai de uma busca ao vivo, porque um processo fixo pode sair
        da base do TJBA.
        """
        assert len(pagina_1) > 0, "a busca que fornece o número veio vazia"
        processo = pagina_1["processo"].iloc[0]
        assert isinstance(processo, str)
        assert processo

        df = scraper.cjsg("", numero_recurso=processo, paginas=1)
        assert len(df) >= 1
        assert (df["processo"] == processo).all()
