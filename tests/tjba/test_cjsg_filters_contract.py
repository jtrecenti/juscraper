"""Filter-propagation contract for TJBA cjsg."""
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, load_sample
from tests.tjba.test_cjsg_contract import BASE, _payload


@responses.activate
def test_cjsg_all_filters_land_in_graphql_body(mocker):
    """All TJBA public filters must reach the GraphQL variables payload."""
    mocker.patch("time.sleep")
    filters: dict[str, Any] = {
        "numero_recurso": "8000001-11.2024.8.05.0001",
        "orgaos": [10, 20],
        "relatores": [1],
        "classe": [100],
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


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJBA` raise ``TypeError`` with
    the field name, instead of being silently dropped (refs #84, #93, #165)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjba").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_data_julgamento_raises_typeerror():
    """TJBA backend GraphQL so expoe filtro de data de publicacao —
    ``InputCJSGTJBA`` herda apenas :class:`DataPublicacaoMixin`, entao
    ``data_julgamento_*`` deve cair como ``extra_forbidden`` -> ``TypeError``
    em vez de ser silently dropped (refs #186)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjba").cjsg,
        "data_julgamento_inicio",
        "dano moral",
        paginas=1,
    )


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


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    "nome_antigo",
    ["query", "termo", "items_per_page", "classes", "data_publicacao_de", "data_publicacao_ate"],
)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """Os aliases deprecados saíram na 0.6.0: o nome antigo levanta ``TypeError``.

    ``items_per_page`` virou ``tamanho_pagina`` e ``classes``, ``classe`` (refs #211, #232).
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjba"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJBAScraper.{metodo}()",
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_filtro_so_nomeado_por_posicao_levanta_typeerror(metodo):
    """Desde a 0.6.0, ``segundo_grau`` e os filtros depois dele só vão por nome."""
    posicionais = ("dano moral", 1, None, None, None, None, None, None, False)
    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper("tjba"), metodo)(*posicionais)
