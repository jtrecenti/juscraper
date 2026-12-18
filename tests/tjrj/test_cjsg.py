"""Integration tests for the TJRJ jurisprudence scraper.

A página 1 de ``"dano moral"`` (2024) pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download`` são buscadas uma vez por módulo, nas fixtures.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjrj.client import TJRJScraper


@pytest.fixture(scope="module")
def tjrj() -> TJRJScraper:
    return jus.scraper("tjrj")


@pytest.fixture(scope="module")
def pagina_1(tjrj: TJRJScraper) -> pd.DataFrame:
    return tjrj.cjsg(pesquisa="dano moral", ano_inicio=2024, ano_fim=2024, paginas=1)


@pytest.fixture(scope="module")
def brutos_1_e_2(tjrj: TJRJScraper) -> list:
    brutos = tjrj.cjsg_download(pesquisa="dano moral", ano_inicio=2024, ano_fim=2024, paginas=range(1, 3))
    assert isinstance(brutos, list)
    return brutos


@pytest.mark.integration
def test_cjsg_busca_simples(pagina_1):
    df = pagina_1
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    for col in ("processo", "classe", "orgao_julgador", "relator", "ementa"):
        assert col in df.columns


@pytest.mark.integration
def test_cjsg_paginacao(tjrj: TJRJScraper, pagina_1, brutos_1_e_2):
    df1 = pagina_1
    df2 = tjrj.cjsg_parse(brutos_1_e_2)
    assert len(df2) > len(df1)
    assert set(df1["cod_documento"]) != set(df2["cod_documento"])


@pytest.mark.integration
def test_cjsg_download_parse_separados(tjrj: TJRJScraper, brutos_1_e_2):
    raw = brutos_1_e_2
    assert isinstance(raw, list) and raw
    assert "DocumentosConsulta" in raw[0]
    df = tjrj.cjsg_parse(raw)
    assert not df.empty
    assert df["ementa"].str.len().max() > 0


@pytest.mark.integration
def test_cjsg_filtro_magistrado_codigo(tjrj: TJRJScraper):
    """Dois magistrados separados por ";", como o formulário: só eles na página 1 (com vírgula, HTTP 500)."""
    df = tjrj.cjsg(pesquisa="dano moral", ano_inicio=2025, ano_fim=2025, magistrado_codigo="13772;16602", paginas=1)
    assert not df.empty
    relatores = df["relator"].str.upper()
    assert relatores.str.contains("ANA MARIA PEREIRA DE OLIVEIRA|ANTONIO MARREIROS", regex=True).all(), set(relatores)
