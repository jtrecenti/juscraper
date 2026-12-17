"""Filter-propagation contract for TJES cjsg/cjpg."""
from datetime import date

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from tests.tjes.test_cjsg_contract import _add_page


@responses.activate
def test_cjsg_all_supported_filters_land_in_query_params(mocker):
    """All TJES cjsg filters supported by the endpoint must reach query params."""
    mocker.patch("time.sleep")
    _add_page(
        "dano moral",
        1,
        "cjsg/no_results.json",
        core="pje2g_mono",
        tamanho_pagina=5,
        busca_exata=True,
        data_inicio="2024-01-01",
        data_fim="2024-03-31",
        relator="FULANO DE TAL",
        orgao_julgador="PRIMEIRA CAMARA",
        classe="APELACAO",
        jurisdicao="VITORIA",
        assunto="DANO MORAL",
        ordenacao="dt_juntada desc",
    )

    df = jus.scraper("tjes").cjsg(
        "dano moral",
        paginas=1,
        core="pje2g_mono",
        tamanho_pagina=5,
        busca_exata=True,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        relator="FULANO DE TAL",
        orgao_julgador="PRIMEIRA CAMARA",
        classe="APELACAO",
        jurisdicao="VITORIA",
        assunto="DANO MORAL",
        ordenacao="dt_juntada desc",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjpg_all_supported_filters_land_in_query_params(mocker):
    """cjpg uses the same filter mapping as cjsg, fixed to core pje1g."""
    mocker.patch("time.sleep")
    _add_page(
        "obrigacao de fazer",
        1,
        "cjpg/no_results.json",
        core="pje1g",
        tamanho_pagina=5,
        busca_exata=True,
        data_inicio="2024-01-01",
        data_fim="2024-03-31",
        relator="JUIZ FULANO",
        orgao_julgador="1A VARA CIVEL",
        classe="PROCEDIMENTO COMUM",
        jurisdicao="VITORIA",
        assunto="OBRIGACAO DE FAZER",
        ordenacao="dt_juntada desc",
    )

    df = jus.scraper("tjes").cjpg(
        "obrigacao de fazer",
        paginas=1,
        tamanho_pagina=5,
        busca_exata=True,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        relator="JUIZ FULANO",
        orgao_julgador="1A VARA CIVEL",
        classe="PROCEDIMENTO COMUM",
        jurisdicao="VITORIA",
        assunto="OBRIGACAO DE FAZER",
        ordenacao="dt_juntada desc",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_ordenacao_do_core_legado_vai_como_sort(mocker):
    """No core ``legado``, a ordenacao usa os campos desse core."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/no_results.json", core="legado", ordenacao="numero_processo_legado asc")

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1, core="legado", ordenacao="numero_processo_legado asc")

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_ordenacao_de_outro_core_falha_antes_da_rede():
    """``dt_juntada`` nao existe no core ``legado``: a API responderia HTTP 500."""
    with pytest.raises(ValidationError, match="nao existe no core 'legado'"):
        jus.scraper("tjes").cjsg("dano moral", paginas=1, core="legado", ordenacao="dt_juntada desc")
    assert len(responses.calls) == 0


# --- Auto-fill de data parcial (TJES não passa por run_auto_chunk) -----------
# Refs bug TJSP cjpg: o pipeline canônico (``apply_input_pipeline_search``)
# autopreenche a data faltante, garantindo que TJES (backend Solr, formato
# ISO) também receba ambas as datas no query param.


@responses.activate
def test_cjpg_so_data_inicio_autopreenche_fim_com_hoje(mocker):
    """Só ``data_julgamento_inicio`` → backend recebe ``dataFim=hoje`` em ISO."""
    mocker.patch("time.sleep")
    hoje_iso = date.today().strftime("%Y-%m-%d")
    _add_page(
        "dano moral",
        1,
        "cjpg/no_results.json",
        core="pje1g",
        data_inicio="2024-01-01",
        data_fim=hoje_iso,
    )

    with pytest.warns(UserWarning, match=r"data_julgamento_fim"):
        df = jus.scraper("tjes").cjpg(
            "dano moral", paginas=1,
            data_julgamento_inicio="2024-01-01",
        )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjpg_so_data_fim_autopreenche_inicio_com_1990(mocker):
    """Só ``data_julgamento_fim`` → backend recebe ``dataIni=1990-01-01``."""
    mocker.patch("time.sleep")
    _add_page(
        "dano moral",
        1,
        "cjpg/no_results.json",
        core="pje1g",
        data_inicio="1990-01-01",
        data_fim="2024-12-31",
    )

    with pytest.warns(UserWarning, match=r"1990-01-01"):
        df = jus.scraper("tjes").cjpg(
            "dano moral", paginas=1,
            data_julgamento_fim="2024-12-31",
        )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(("metodo", "core"), [("cjsg", "pje2g"), ("cjpg", "pje1g")])
@responses.activate
def test_datas_brasileiras_chegam_em_iso_ao_solr(metodo, core):
    _add_page("dano moral", 1, f"{metodo}/no_results.json", core=core, data_inicio="2024-01-01", data_fim="2024-03-31")
    df = getattr(jus.scraper("tjes", sleep_time=0), metodo)(
        "dano moral", paginas=1, data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/03/2024",
    )
    assert isinstance(df, pd.DataFrame)
