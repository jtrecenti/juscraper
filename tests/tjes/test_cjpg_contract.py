"""Offline contract tests for TJES cjpg."""
import json

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.core.parse_utils import normalizar_texto
from tests._helpers import load_sample
from tests.tjes.test_cjsg_contract import BASE, _add_page, _params

CJPG_MIN_COLUMNS = {"processo", "ementa", "relator", "orgao_julgador", "classe", "assunto", "dt_juntada"}


def _add_empty_page(pesquisa: str, pagina: int, **kwargs) -> None:
    """Registra uma resposta 200 com corpo vazio (glitch transitório do backend, #275)."""
    responses.add(
        responses.GET,
        BASE,
        body="",
        status=200,
        match=[query_param_matcher(_params(pesquisa, pagina, **kwargs))],
    )


@responses.activate
def test_cjpg_typical_com_paginacao(mocker):
    """Multi-page first-instance query exercises the pje1g paginator."""
    mocker.patch("time.sleep")
    _add_page(
        "obrigacao de fazer",
        1,
        "cjpg/results_normal_page_01.json",
        core="pje1g",
    )
    _add_page(
        "obrigacao de fazer",
        2,
        "cjpg/results_normal_page_02.json",
        core="pje1g",
    )

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=range(1, 3))

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJPG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjpg_single_page(mocker):
    """First-instance search uses the pje1g core and returns a DataFrame."""
    mocker.patch("time.sleep")
    _add_page(
        "obrigacao de fazer",
        1,
        "cjpg/results_normal_page_01.json",
        core="pje1g",
    )

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJPG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjpg_no_results(mocker):
    """Zero-result first-instance query returns an empty DataFrame."""
    mocker.patch("time.sleep")
    _add_page(
        "juscraper_probe_zero_hits_xyzqwe",
        1,
        "cjpg/no_results.json",
        core="pje1g",
    )

    df = jus.scraper("tjes").cjpg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@responses.activate
def test_cjpg_empty_body_retried_then_succeeds(mocker):
    """Corpo vazio transitório do backend é retentado e a query conclui (#275)."""
    # patch global: cobre o backoff de retry (core.http) e o sleep de paginacao (tjes.download)
    mocker.patch("time.sleep")
    _add_empty_page("obrigacao de fazer", 1, core="pje1g")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJPG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjpg_empty_body_persistent_raises_invalid_json(mocker):
    """Corpo vazio persistente levanta InvalidJSONResponseError, não JSONDecodeError opaco (#275)."""
    # patch global: cobre o backoff de retry (core.http) e o sleep de paginacao (tjes.download)
    mocker.patch("time.sleep")
    for _ in range(3):
        _add_empty_page("obrigacao de fazer", 1, core="pje1g")

    with pytest.raises(InvalidJSONResponseError):
        jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1)


@responses.activate
def test_cjpg_traz_o_inteiro_teor_da_sentenca(mocker):
    """O core ``pje1g`` entrega o texto da sentença em ``inteiro_teor``, sem ementa nem acórdão (#1111)."""
    mocker.patch("time.sleep")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")
    documentos = json.loads(load_sample("tjes", "cjpg/results_normal_page_01.json"))["docs"]

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1)

    assert df["inteiro_teor"].tolist() == [normalizar_texto(doc["inteiro_teor"]) for doc in documentos]
    assert df["inteiro_teor"].notna().all()
    assert df["ementa"].isna().all()
    assert df["acordao"].isna().all()


@responses.activate
def test_cjpg_traz_comarca_e_id_comarca(mocker):
    """O core ``pje1g`` traz a comarca da sentença, que o ``cjsg`` não tem (#1111)."""
    mocker.patch("time.sleep")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")
    documentos = json.loads(load_sample("tjes", "cjpg/results_normal_page_01.json"))["docs"]

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1)

    assert df["comarca"].tolist() == [doc["comarca"] for doc in documentos]
    assert df["id_comarca"].tolist() == [doc["id_comarca"] for doc in documentos]
    primeira = df.iloc[0]
    assert (primeira["comarca"], primeira["id_comarca"]) == ("Montanha", 52)


@responses.activate
def test_cjpg_sem_resultados_traz_comarca_e_id_comarca(mocker):
    """A busca vazia do ``cjpg`` já traz as colunas do ``pje1g`` (#1111)."""
    mocker.patch("time.sleep")
    _add_page("juscraper_probe_zero_hits_xyzqwe", 1, "cjpg/no_results.json", core="pje1g")

    df = jus.scraper("tjes").cjpg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert df.empty
    assert {"comarca", "id_comarca"} <= set(df.columns)
