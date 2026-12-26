"""Propagação dos filtros do ``cjsg`` e do ``cjpg`` do TJTO ao corpo do formulário.

O backend Solr usa ``tempo_julgados='pers'`` (intervalo próprio) quando
``dat_jul_ini``/``dat_jul_fim`` vêm preenchidos; o pipeline os deixa em
``dd/mm/yyyy`` (o ``BACKEND_DATE_FORMAT`` do schema), como o builder os envia.
O ``cjpg`` é o mesmo payload com ``tip_criterio_inst='1'``; as instâncias do ``cjsg``
estão em ``test_instancias_contract.py``.
"""
from datetime import datetime

import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjto.download import BASE_URL, ESCOPO_DA_INSTANCIA, PRIMEIRO_GRAU, Escopo, build_cjsg_payload
from juscraper.courts.tjto.schemas import InputCJPGTJTO, InputCJSGTJTO
from tests._helpers import corpo_form_enviado, load_sample


def _add_post(expected_payload: dict, sample: str) -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjto", sample),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[urlencoded_params_matcher(expected_payload, allow_blank=True)],
    )


# Por método: o schema, a pesquisa, o tipo de documento, o ``type_minuta`` dele e o escopo.
_FILTROS_POR_METODO: dict[str, tuple[type[InputCJSGTJTO] | type[InputCJPGTJTO], str, str, str, Escopo]] = {
    "cjsg": (InputCJSGTJTO, "dano moral", "decisoes", "2", ESCOPO_DA_INSTANCIA["segundo_grau"]),
    "cjpg": (InputCJPGTJTO, '"dano moral"', "sentencas", "3", PRIMEIRO_GRAU),
}


@pytest.mark.parametrize("metodo", list(_FILTROS_POR_METODO))
@responses.activate
def test_todos_os_filtros_chegam_ao_corpo(mocker, metodo):
    """Todo filtro público do TJTO chega ao corpo do formulário."""
    mocker.patch("time.sleep")
    schema, pesquisa, tipo_documento, type_minuta, escopo = _FILTROS_POR_METODO[metodo]
    _add_post(
        build_cjsg_payload(
            schema.model_validate({
                "pesquisa": pesquisa,
                "tipo_documento": tipo_documento,
                "ordenacao": "ASC",
                "numero_processo": "0000000-00.0000.0.00.0000",
                "data_julgamento_inicio": "01/01/2024",
                "data_julgamento_fim": "31/03/2024",
                "soementa": True,
            }),
            start=0,
            escopo=escopo,
        ),
        sample=f"{metodo}/no_results.html",
    )

    df = getattr(jus.scraper("tjto"), metodo)(
        pesquisa,
        paginas=1,
        tipo_documento=tipo_documento,
        ordenacao="ASC",
        numero_processo="0000000-00.0000.0.00.0000",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        soementa=True,
        **({"turmas_recursais": False} if metodo == "cjsg" else {}),
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do Solr ficam pinados aqui.
    assert corpo_form_enviado(responses.calls[0].request) == {
        "start": "0",
        "rows": "20",
        "type_minuta_selected": type_minuta,
        "q": pesquisa,
        **escopo.campos,
        "tip_criterio_data": "ASC",
        "numero_processo": "0000000-00.0000.0.00.0000",
        "tempo_julgados": "pers",
        "dat_jul_ini": "01/01/2024",
        "dat_jul_fim": "31/03/2024",
        "soementa": "on",
    }


@responses.activate
def test_cjsg_tipo_documento_decisoes_le_a_pagina_de_decisoes(mocker):
    """``tipo_documento="decisoes"`` pede ``type_minuta`` 2 e lê a página real de decisões.

    Fica offline porque a integração do TJTO cabe em 4 POSTs (ver ``test_cjsg.py``).
    """
    mocker.patch("time.sleep")
    _add_post(
        build_cjsg_payload(
            InputCJSGTJTO(pesquisa="direito", tipo_documento="decisoes"), escopo=ESCOPO_DA_INSTANCIA["segundo_grau"]
        ),
        sample="cjsg/decisoes_single_page.html",
    )

    df = jus.scraper("tjto").cjsg("direito", paginas=1, tipo_documento="decisoes", turmas_recursais=False)

    assert len(df) == 3
    assert df["processo"].notna().all()


# --- Auto-fill de data parcial (TJTO não passa por dividir_em_janelas) -----------
# Refs bug TJSP cjpg: o pipeline canônico (``apply_input_pipeline_search``)
# autopreenche a data faltante para que backends sem auto-chunk (como TJTO
# cjpg) também recebam ambas as datas.


def _add_post_cjpg(data_julgamento_inicio: str, data_julgamento_fim: str) -> None:
    payload = build_cjsg_payload(
        InputCJPGTJTO(
            pesquisa='"dano moral"',
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
        ),
        escopo=PRIMEIRO_GRAU,
    )
    _add_post(payload, sample="cjpg/no_results.html")


@responses.activate
def test_cjpg_so_data_inicio_autopreenche_fim_com_hoje(mocker):
    """Só ``data_julgamento_inicio`` → backend recebe ``dat_jul_fim=hoje``."""
    mocker.patch("time.sleep")
    _add_post_cjpg("01/01/2024", datetime.now().astimezone().strftime("%d/%m/%Y"))

    with pytest.warns(UserWarning, match=r"data_julgamento_fim"):
        df = jus.scraper("tjto").cjpg('"dano moral"', paginas=1, data_julgamento_inicio="01/01/2024")

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjpg_so_data_fim_autopreenche_inicio_com_1990(mocker):
    """Só ``data_julgamento_fim`` → backend recebe ``dat_jul_ini=01/01/1990``."""
    mocker.patch("time.sleep")
    _add_post_cjpg("01/01/1990", "31/12/2024")

    with pytest.warns(UserWarning, match=r"01/01/1990"):
        df = jus.scraper("tjto").cjpg('"dano moral"', paginas=1, data_julgamento_fim="31/12/2024")

    assert isinstance(df, pd.DataFrame)
