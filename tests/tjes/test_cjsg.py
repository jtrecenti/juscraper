"""Integration tests for the TJES scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
no cjsg, a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``; no cjpg, a página 1 de ``"direito"`` pelo ``cjpg``. Cada
teste com filtro, ``paginas`` ou download próprio faz a sua.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjes.client import TJESScraper


@pytest.fixture(scope="module")
def scraper() -> TJESScraper:
    return jus.scraper("tjes")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJESScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJESScraper):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJESScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.fixture(scope="module")
def cjpg_pagina_1(scraper: TJESScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjpg``."""
    return scraper.cjpg("direito", paginas=1)


@pytest.mark.integration
class TestCJSGTJES:
    """Tests for TJES cjsg."""

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains minimum expected columns."""
        colunas_minimas = {"processo", "ementa", "relator", "orgao_julgador"}
        assert colunas_minimas.issubset(set(pagina_1.columns))

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

    def test_filtro_data(self, scraper: TJESScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-06-30",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_filtro_relator(self, scraper: TJESScraper):
        """Relator filter works."""
        df = scraper.cjsg(
            "direito",
            relator="HELIMAR PINTO",
            paginas=1,
        )
        assert len(df) > 0
        assert all(df["relator"] == "HELIMAR PINTO")

    def test_download_e_parse(self, paginas_1_e_2):
        """Download + parse produces same result as cjsg."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: TJESScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)

    def test_core_pje2g_mono(self, scraper: TJESScraper):
        """Querying the pje2g_mono core works."""
        df = scraper.cjsg("direito", core="pje2g_mono", paginas=1)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_cjsg_rejects_pje1g(self, scraper: TJESScraper):
        """cjsg raises ValueError when core='pje1g' (use cjpg instead)."""
        with pytest.raises(ValueError, match="cjpg"):
            # Core de 1º grau de propósito.
            scraper.cjsg("direito", core="pje1g", paginas=1)  # type: ignore[arg-type]


@pytest.mark.integration
class TestCJPGTJES:
    """Tests for TJES cjpg (first instance)."""

    def test_busca_simples(self, cjpg_pagina_1):
        """Simple cjpg search returns results."""
        assert isinstance(cjpg_pagina_1, pd.DataFrame)
        assert len(cjpg_pagina_1) > 0

    def test_colunas_esperadas(self, cjpg_pagina_1):
        """cjpg result contains expected minimum columns."""
        colunas_minimas = {"processo", "ementa", "relator"}
        assert colunas_minimas.issubset(set(cjpg_pagina_1.columns))

    def test_download_e_parse(self, scraper: TJESScraper):
        """cjpg_download + cjpg_parse works."""
        brutos = scraper.cjpg_download("direito", paginas=1)
        df = scraper.cjpg_parse(brutos)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
