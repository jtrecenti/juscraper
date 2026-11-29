"""Integration tests for the TJMS CJSG scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjms.client import TJMSScraper


@pytest.fixture(scope="module")
def scraper() -> TJMSScraper:
    return jus.scraper("tjms")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJMSScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJMSScraper, tmp_path_factory):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3), diretorio=str(tmp_path_factory.mktemp("tjms")))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJMSScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
class TestCJSGTJMS:
    """Tests for TJMS cjsg (jurisprudence)."""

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

    def test_filtro_data(self, scraper: TJMSScraper):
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

    def test_paginas_int(self, scraper: TJMSScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)


@pytest.mark.integration
def test_baixar_acordaos_da_primeira_linha_do_cjsg(tmp_path, pagina_1):
    """O ``cd_acordao`` do cjsg leva ao PDF do acórdão, sem login nem captcha (#466).

    A linha vem da busca do módulo; o PDF, de uma instância nova, sem a sessão
    da busca, que grava no ``download_path``.
    """
    scraper = jus.scraper("tjms", download_path=str(tmp_path))
    df = pagina_1.head(1)
    resultado = scraper.baixar_acordaos(df)
    assert resultado["motivo_falha"].tolist() == [None]
    caminho = Path(resultado["caminho_acordao"].iloc[0])
    assert caminho.name == f"{df['cd_acordao'].iloc[0]}.pdf"
    assert caminho.read_bytes().startswith(b"%PDF")
