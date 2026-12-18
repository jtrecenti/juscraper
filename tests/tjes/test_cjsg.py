"""Integration tests for the TJES scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. No cjpg, a página 1 de
``"direito"`` pelo ``cjpg`` é feita uma vez por módulo, na fixture. Cada teste
com filtro, ``paginas`` ou download próprio faz a sua.
"""
import pandas as pd
import pytest
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.tjes.client import TJESScraper
from tests._cjsg_integracao import CJSGComum


@pytest.fixture(scope="module")
def scraper_cjpg() -> TJESScraper:
    """Raspador do cjpg; o cjsg usa o ``scraper`` da classe ``CJSGComum``."""
    return jus.scraper("tjes")


@pytest.fixture(scope="module")
def cjpg_pagina_1(scraper_cjpg: TJESScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjpg``."""
    return scraper_cjpg.cjpg("direito", paginas=1)


@pytest.mark.integration
class TestCJSGTJES(CJSGComum):
    """Tests for TJES cjsg."""

    raspador = TJESScraper
    colunas_minimas = ("processo", "ementa", "relator", "orgao_julgador")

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

    def test_busca_exata(self, scraper: TJESScraper):
        """A busca exata traz resultados (com ``exact_match=true``, o portal devolvia 0)."""
        df = scraper.cjsg(
            "dano moral",
            busca_exata=True,
            data_julgamento_inicio="2024-03-01",
            data_julgamento_fim="2024-03-31",
            paginas=1,
        )
        assert len(df) > 0

    def test_core_pje2g_mono(self, scraper: TJESScraper):
        """Querying the pje2g_mono core works."""
        df = scraper.cjsg("direito", core="pje2g_mono", paginas=1)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_cjsg_rejects_pje1g(self, scraper: TJESScraper):
        """cjsg raises ValidationError when core='pje1g' (use cjpg instead)."""
        with pytest.raises(ValidationError, match="cjpg"):
            # Core de 1º grau de propósito.
            scraper.cjsg("direito", core="pje1g", paginas=1)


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

    def test_download_e_parse(self, scraper_cjpg: TJESScraper):
        """cjpg_download + cjpg_parse works."""
        brutos = scraper_cjpg.cjpg_download("direito", paginas=1)
        df = scraper_cjpg.cjpg_parse(brutos)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_busca_exata(self, scraper_cjpg: TJESScraper):
        """A busca exata traz resultados (com ``exact_match=true``, o portal devolvia 0)."""
        df = scraper_cjpg.cjpg(
            "dano moral",
            busca_exata=True,
            data_julgamento_inicio="2024-03-01",
            data_julgamento_fim="2024-03-31",
            paginas=1,
        )
        assert len(df) > 0
