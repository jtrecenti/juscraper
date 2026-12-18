"""Integration tests for the TJES scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. No cjpg, a página 1 de
``"direito"`` pelo ``cjpg`` é feita uma vez por módulo, na fixture. Cada teste
com filtro, ``paginas`` ou download próprio faz a sua.
"""
from collections.abc import Callable
from functools import cache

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


@pytest.fixture(scope="module")
def total_sem_filtro() -> Callable[[str], int]:
    """Total de ``"dano moral"`` sem filtro em cada core, contado uma vez por módulo."""
    scraper = jus.scraper("tjes")

    @cache
    def total(core: str) -> int:
        if core == "pje1g":
            brutos = scraper.cjpg_download("dano moral", paginas=1, tamanho_pagina=1)
        else:
            brutos = scraper.cjsg_download("dano moral", core=core, paginas=1, tamanho_pagina=1)
        assert isinstance(brutos, list)
        return int(brutos[0]["total"])

    return total


def _conferir_filtro(total_sem_filtro: int, com_filtro: list | str, parse, coluna: str, valor: str) -> None:
    """O filtro reduz o total, e a página 1 traz só ``valor`` na ``coluna``."""
    assert isinstance(com_filtro, list)
    assert 0 < com_filtro[0]["total"] < total_sem_filtro
    df = parse(com_filtro)
    assert len(df) > 0
    assert set(df[coluna]) == {valor}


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

    @pytest.mark.parametrize(
        ("core", "relator"),
        [("legado", "ADALTO DIAS TRISTÃO"), ("turma_recursal_legado", "PAULO ABIGUENEM ABIB")],
    )
    def test_filtro_relator_nos_cores_legados(self, scraper: TJESScraper, total_sem_filtro, core, relator):
        """Nos cores legados, o relator filtra pelo campo do core.

        Com ``magistrado``, o valor virava busca no texto: em 18/12/2026, 7 de
        50 linhas de ADALTO DIAS TRISTÃO no ``legado``.
        """
        com_filtro = scraper.cjsg_download("dano moral", core=core, relator=relator, paginas=1)
        _conferir_filtro(total_sem_filtro(core), com_filtro, scraper.cjsg_parse, "relator", relator)

    def test_filtro_classe_na_turma_recursal_legado(self, scraper: TJESScraper, total_sem_filtro):
        """A classe do ``turma_recursal_legado`` filtra pelo ``classe_processo``; no outro campo, virava texto."""
        classe = "Embargos de Declaração"
        com_filtro = scraper.cjsg_download("dano moral", core="turma_recursal_legado", classe=classe, paginas=1)
        _conferir_filtro(total_sem_filtro("turma_recursal_legado"), com_filtro, scraper.cjsg_parse, "classe", classe)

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

    def test_filtro_comarca(self, scraper_cjpg: TJESScraper, total_sem_filtro):
        """``comarca`` restringe o ``cjpg`` à comarca pedida, que a coluna ``comarca`` confere."""
        com_filtro = scraper_cjpg.cjpg_download("dano moral", paginas=1, comarca="Vitória")
        _conferir_filtro(total_sem_filtro("pje1g"), com_filtro, scraper_cjpg.cjpg_parse, "comarca", "Vitória")
