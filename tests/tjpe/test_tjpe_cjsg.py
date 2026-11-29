"""Integration tests for the TJPE scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjpe.client import TJPEScraper


@pytest.fixture(scope="module")
def scraper() -> TJPEScraper:
    return jus.scraper("tjpe")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJPEScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJPEScraper) -> pd.DataFrame:
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download`` + ``cjsg_parse``."""
    brutos = scraper.cjsg_download("direito", paginas=range(1, 3))
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
class TestCJSGTJPE:
    """Tests for cjsg of TJPE."""

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains minimum expected columns."""
        colunas_minimas = {"processo", "relator", "ementa", "data_julgamento"}
        assert colunas_minimas.issubset(set(pagina_1.columns))

    def test_monocraticas_tem_coluna_ementa(self, scraper: TJPEScraper):
        """Monocráticas saem com a coluna ``ementa``, ausente (o bloco não tem ementa).

        "dano moral" tem monocráticas. Se este teste cai no ``UserWarning`` de
        "Nenhum documento encontrado" e os de acórdãos passam, a pesquisa de
        monocráticas está fora do ar no portal (madrugada de 29/11/2026):
        confira no portal e rode de novo.
        """
        df = scraper.cjsg("dano moral", paginas=1, tipo_decisao="monocraticas")
        assert len(df) > 0
        assert df["ementa"].map(pd.isna).all()

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

    def test_download_e_parse(self, paginas_1_e_2):
        """cjsg_download + cjsg_parse returns a DataFrame with results."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: TJPEScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)
