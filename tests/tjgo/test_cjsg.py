"""Integration tests for the TJGO jurisprudence scraper.

A página 1 de ``"dano moral"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download`` são buscadas uma vez por módulo, nas fixtures.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjgo.client import TJGOScraper

# Desde 12/11/2026 (Projudi 3.194.1) o portal valida no servidor o token
# Cloudflare Turnstile, que o raspador não envia: toda busca volta vazia, com
# ``UserWarning``. Estrito para avisar quando o portal voltar a responder.
TURNSTILE = pytest.mark.xfail(
    raises=UserWarning,
    reason="TJGO exige o token Cloudflare Turnstile desde 12/11/2026 (Projudi 3.194.1)",
    strict=True,
)


@pytest.fixture(scope="module")
def tjgo() -> TJGOScraper:
    return jus.scraper("tjgo")


@pytest.fixture(scope="module")
def pagina_1(tjgo: TJGOScraper) -> pd.DataFrame:
    return tjgo.cjsg(pesquisa="dano moral", paginas=1)


@pytest.fixture(scope="module")
def brutos_1_e_2(tjgo: TJGOScraper) -> list:
    brutos = tjgo.cjsg_download(pesquisa="dano moral", paginas=range(1, 3))
    assert isinstance(brutos, list)
    return brutos


@pytest.mark.integration
@TURNSTILE
def test_cjsg_busca_simples(pagina_1):
    df = pagina_1
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    for col in ("processo", "serventia", "relator", "tipo_ato", "texto"):
        assert col in df.columns


@pytest.mark.integration
@TURNSTILE
def test_cjsg_paginacao(tjgo: TJGOScraper, pagina_1, brutos_1_e_2):
    df1 = pagina_1
    df2 = tjgo.cjsg_parse(brutos_1_e_2)
    assert len(df2) > len(df1)
    # Second page must contain processos not in the first
    extra = set(df2["processo"]) - set(df1["processo"])
    assert extra


@pytest.mark.integration
@TURNSTILE
def test_cjsg_download_parse_separados(tjgo: TJGOScraper, brutos_1_e_2):
    raw = brutos_1_e_2
    assert isinstance(raw, list) and raw
    assert 'search-result' in raw[0]
    df = tjgo.cjsg_parse(raw)
    assert not df.empty
    assert df["texto"].str.len().max() > 0
