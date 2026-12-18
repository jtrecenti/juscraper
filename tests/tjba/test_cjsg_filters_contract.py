"""Filter-propagation contract for TJBA cjsg."""
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from tests._helpers import corpo_json_enviado, load_sample
from tests.tjba.test_cjsg_contract import BASE, _payload


@responses.activate
def test_cjsg_all_filters_land_in_graphql_body(mocker):
    """All TJBA public filters must reach the GraphQL variables payload."""
    mocker.patch("time.sleep")
    filters: dict[str, Any] = {
        "numero_recurso": "8000001-11.2024.8.05.0001",
        "orgaos": [5, 4],
        "relatores": ["ISABELA KRUSCHEWSKY PEDREIRA DA SILVA"],
        "classe": [198],
        "data_publicacao_inicio": "2024-01-01",
        "data_publicacao_fim": "2024-03-31",
        "segundo_grau": False,
        "turmas_recursais": True,
        "tipo_acordaos": False,
        "tipo_decisoes_monocraticas": True,
        "ordenado_por": "relevancia",
        "tamanho_pagina": 5,
    }
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjba", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload("dano moral", 1, **filters))],
    )

    df = jus.scraper("tjba").cjsg("dano moral", paginas=[2], **filters)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_data_publicacao_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend GraphQL.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJBA`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT`` (cai no default ``%d/%m/%Y``), o
    backend recebe ``01/01/2024`` cru e o matcher dispara
    ``ConnectionError`` (refs #182, #173, #167)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjba", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload(
            "dano moral",
            0,
            data_publicacao_inicio="2024-01-01",
            data_publicacao_fim="2024-03-31",
        ))],
    )

    df = jus.scraper("tjba").cjsg(
        "dano moral",
        paginas=1,
        data_publicacao_inicio="01/01/2024",
        data_publicacao_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_relatores_vao_pelo_nome(mocker):
    """``relatores`` vai em ``decisaoFilter.relatores`` com o nome; o id do relator dava 0 resultados."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST, BASE, body=load_sample("tjba", "cjsg/no_results.json"), status=200,
        content_type="application/json",
    )

    jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores=["ISABELA KRUSCHEWSKY PEDREIRA DA SILVA"])

    filtro = corpo_json_enviado(responses.calls[0].request)["variables"]["decisaoFilter"]
    assert filtro["relatores"] == ["ISABELA KRUSCHEWSKY PEDREIRA DA SILVA"]


@pytest.mark.parametrize("relatores", [[10], ["10"], ["ISABELA KRUSCHEWSKY PEDREIRA DA SILVA", " 7 "]])
def test_relatores_recusa_id_numerico(relatores):
    """O id numérico do relator não filtra; o schema o recusa em vez de devolver 0 resultados."""
    with pytest.raises(ValidationError, match="relatores"):
        jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores=relatores)
