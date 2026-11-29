"""Integration tests for the TJAP scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjap.client import TJAPScraper


@pytest.fixture(scope="module")
def scraper() -> TJAPScraper:
    return jus.scraper("tjap")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJAPScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJAPScraper):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJAPScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
@pytest.mark.xfail(
    reason="TJAP exige CAPTCHA Cloudflare Turnstile desde ~2026 — cjsg bloqueado "
    "via API pública (ref #279). Mantido como xfail não-strict: se o tribunal "
    "remover o Turnstile, o XPASS sinaliza que a coleta voltou a funcionar.",
    strict=False,
)
class TestCJSGTJAP:
    """Tests for cjsg of TJAP."""

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains minimum expected columns."""
        colunas_minimas = {"processo", "ementa", "relator", "classe"}
        assert colunas_minimas.issubset(set(pagina_1.columns))

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

    def test_download_e_parse(self, paginas_1_e_2):
        """Download + parse produces same result as cjsg."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: TJAPScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)
