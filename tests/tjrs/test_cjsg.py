import pandas as pd
import pytest

from juscraper.common.cnj import CNJ_FORMATADO
from juscraper.courts.tjrs.client import TJRSScraper
from juscraper.courts.tjrs.parse import FIELDSET_EM_BASE64


@pytest.mark.integration
def test_cjsg_basic_dataframe():
    scraper = TJRSScraper()
    df = scraper.cjsg("direito civil", paginas=1)
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert {"ementa", "url"}.issubset(set(df.columns))
    assert df["ementa"].notnull().all()
    assert df["url"].notnull().sum() > 0
    # O Solr guarda o CNJ só com os dígitos; ``processo`` sai formatado (#1145).
    assert df["processo"].str.fullmatch(CNJ_FORMATADO, na=False).all(), df["processo"].tolist()
    # O texto das decisões do eproc sai decodificado do Base64, sem o HTML (#1325).
    eproc = df[df["documento_text"].str.startswith(FIELDSET_EM_BASE64, na=False)]
    assert not eproc.empty
    assert eproc["inteiro_teor"].notnull().all()
    assert not eproc["inteiro_teor"].str.contains(r"<\?xml|<html|</p>", case=False).any()
    assert eproc["inteiro_teor"].str.contains("Tribunal de Justiça do Estado do Rio Grande do Sul").all()


@pytest.mark.integration
def test_cjsg_parametros_secao():
    scraper = TJRSScraper()
    df_civel = scraper.cjsg("família", paginas=1, secao="civel")
    df_crime = scraper.cjsg("homicídio", paginas=1, secao="crime")
    assert isinstance(df_civel, pd.DataFrame)
    assert not df_civel.empty
    assert "ementa" in df_civel.columns
    assert df_civel["ementa"].notnull().all()
    assert isinstance(df_crime, pd.DataFrame)
    assert not df_crime.empty
    assert "ementa" in df_crime.columns
    assert df_crime["ementa"].notnull().all()
    # O filtro precisa restringir de fato a seção, não só devolver linhas.
    assert (df_civel["secao"] == "CIVEL").all()
    assert (df_crime["secao"] == "CRIME").all()


@pytest.mark.integration
def test_cjsg_paginas_range():
    scraper = TJRSScraper()
    df = scraper.cjsg("acórdão", paginas=range(1, 4))
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 30, f"Esperado 30 linhas (3 páginas), mas retornou {len(df)}"
    assert df.duplicated().sum() == 0
    assert {"ementa", "url"}.issubset(set(df.columns))
    assert df["ementa"].notnull().all()
    assert df["url"].notnull().sum() > 0


@pytest.mark.integration
def test_cjsg_paginas_int():
    scraper = TJRSScraper()
    df = scraper.cjsg("acórdão", paginas=2)
    assert len(df) == 20, f"Esperado 20 linhas (2 páginas), mas retornou {len(df)}"
