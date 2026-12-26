"""Offline contract tests for TJES cjpg."""
import json

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.common.identidade import atualizar_busca_gravada, identidade_da_busca
from juscraper.common.texto import normalizar_texto
from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.courts.tjes.schemas import InputCJPGTJES
from tests._helpers import load_sample
from tests.tjes._cjsg_contract import BASE, TAMANHO_DOS_SAMPLES, _add_page, _params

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

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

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

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJPG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjpg_no_results(mocker):
    """Zero-result first-instance query returns an empty DataFrame, com as colunas do ``pje1g`` (#1111)."""
    mocker.patch("time.sleep")
    _add_page(
        "juscraper_probe_zero_hits_xyzqwe",
        1,
        "cjpg/no_results.json",
        core="pje1g",
    )

    df = jus.scraper("tjes").cjpg("juscraper_probe_zero_hits_xyzqwe", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert isinstance(df, pd.DataFrame)
    assert df.empty
    assert {"comarca", "id_comarca"} <= set(df.columns)


@responses.activate
def test_cjpg_empty_body_retried_then_succeeds(mocker):
    """Corpo vazio transitório do backend é retentado e a query conclui (#275)."""
    # patch global: cobre o backoff de retry (core.http) e o sleep de paginacao (tjes.download)
    mocker.patch("time.sleep")
    _add_empty_page("obrigacao de fazer", 1, core="pje1g")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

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
        jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)


@responses.activate
def test_cjpg_traz_o_inteiro_teor_e_a_comarca_da_sentenca(mocker):
    """O core ``pje1g`` entrega o texto da sentença em ``inteiro_teor``, sem ementa nem acórdão, e a comarca (#1111)."""
    mocker.patch("time.sleep")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")
    documentos = json.loads(load_sample("tjes", "cjpg/results_normal_page_01.json"))["docs"]

    df = jus.scraper("tjes").cjpg("obrigacao de fazer", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert df["inteiro_teor"].tolist() == [normalizar_texto(doc["inteiro_teor"]) for doc in documentos]
    assert df["inteiro_teor"].notna().all()
    assert df["ementa"].isna().all()
    assert df["acordao"].isna().all()
    assert df["comarca"].tolist() == [doc["comarca"] for doc in documentos]
    assert df["id_comarca"].tolist() == [doc["id_comarca"] for doc in documentos]


def test_cjpg_download_le_a_coleta_parcial_com_as_colunas_do_pje1g(mocker):
    """A tabela vazia da coleta parcial do ``cjpg`` traz ``comarca`` e ``id_comarca``, como o ``cjpg_parse`` (#1111)."""
    baixar = mocker.patch("juscraper.courts.tjes.download.baixar_paginas_pedidas", return_value=[])

    jus.scraper("tjes").cjpg_download("obrigacao de fazer", paginas=1)

    ler_parcial = baixar.call_args.args[3].ler_parcial
    assert {"comarca", "id_comarca"} <= set(ler_parcial([]).columns)


# --- data_julgamento_*, o nome antigo de data_juntada_* ---


@responses.activate
def test_cjpg_com_o_nome_antigo_da_data_faz_a_mesma_busca_com_aviso(mocker):
    mocker.patch("time.sleep")
    _add_page(
        "obrigacao de fazer", 1, "cjpg/results_normal_page_01.json",
        core="pje1g", data_inicio="2024-03-01", data_fim="2024-03-31",
    )

    with pytest.warns(DeprecationWarning, match=r"data_julgamento_\* está deprecado no cjpg.*use data_juntada_\*"):
        df = jus.scraper("tjes").cjpg(
            "obrigacao de fazer", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES,
            data_julgamento_inicio="01/03/2024", data_julgamento_fim="31/03/2024",
        )

    assert len(df) > 0


@responses.activate
def test_cjpg_recusa_o_nome_antigo_da_data_junto_do_novo():
    with pytest.raises(ValueError, match="nome antigo"):
        jus.scraper("tjes").cjpg("x", data_julgamento_inicio="01/03/2024", data_juntada_fim="31/03/2024")

    assert not responses.calls


@pytest.mark.parametrize("datas", [{}, {"data_juntada_inicio": "2024-03-01", "data_juntada_fim": "2024-03-31"}])
def test_cjpg_continua_a_pasta_gravada_com_o_nome_antigo_da_data(datas):
    atual = identidade_da_busca(InputCJPGTJES(pesquisa="x", **datas), tribunal="TJES", metodo="cjpg")
    antiga = {campo.replace("data_juntada", "data_julgamento"): valor for campo, valor in atual["busca"].items()}
    gravada = {**atual, "busca": antiga}

    assert gravada != atual
    assert atualizar_busca_gravada(gravada) == atual
