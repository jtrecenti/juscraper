"""Contratos offline do ``contar_decisoes`` do STF: um pedido, a contagem de cada tipo de documento."""
import json

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.stf.download import BASE_URL
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, corpo_json_enviado, load_sample
from tests.stf._collection_helpers import TODOS_OS_FILTROS, assert_filtros_no_corpo

FILTROS = {nome: valor for nome, valor in TODOS_OS_FILTROS.items() if nome != "base"}


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="token-de-teste")


def _responder(sample: str) -> None:
    responses.add(responses.POST, BASE_URL, body=load_sample("stf", sample), content_type="application/json")


@responses.activate
def test_um_pedido_conta_cada_tipo(stf):
    _responder("contar_decisoes/results_normal.json")

    contagem = stf.contar_decisoes("pejotização")

    assert contagem == {"acordaos": 441, "decisoes": 3491, "sumulas": 0, "informativos": 0}
    assert list(contagem) == ["acordaos", "decisoes", "sumulas", "informativos"]
    [chamada] = responses.calls
    corpo = corpo_json_enviado(chamada.request)
    assert (corpo["size"], list(corpo["aggs"])) == (0, ["base_agg"])


@responses.activate
def test_filtros_chegam_ao_corpo_e_a_classe_a_contagem(stf):
    """Com ``classe``, a contagem vem aninhada no filtro dela."""
    _responder("listar_facetas/acordaos_filtered.json")

    contagem = stf.contar_decisoes("pejotização", **{**FILTROS, "classe": ["RCL", "are"]})

    assert contagem == {"acordaos": 436, "decisoes": 3370, "sumulas": 0, "informativos": 0}
    corpo = corpo_json_enviado(responses.calls[0].request)
    assert_filtros_no_corpo(corpo, "pejotização", ["Rcl", "ARE"])
    assert corpo["aggs"]["base_agg"]["filter"]["bool"]["must"] == [
        {"terms": {"processo_classe_processual_unificada_classe_sigla.keyword": ["Rcl", "ARE"]}}
    ]


@pytest.mark.parametrize("falta", ["aggregations", "decisoes"])
@responses.activate
def test_resposta_sem_a_contagem_de_um_tipo_levanta(stf, falta):
    resposta = json.loads(load_sample("stf", "contar_decisoes/results_normal.json"))
    if falta == "aggregations":
        del resposta["result"]["aggregations"]
    else:
        del resposta["result"]["aggregations"]["base_agg"]["buckets"][falta]
    responses.add(responses.POST, BASE_URL, json=resposta)

    with pytest.raises(PaginaInesperadaError, match=r"sem a contagem de .*decisoes"):
        stf.contar_decisoes("pejotização")


def test_base_e_os_filtros_da_listagem_levantam_typeerror(stf):
    """``base`` saiu: a contagem traz todas, e a da 0.7.0, de uma base só, é a do ``listar_facetas``."""
    assert_unknown_kwarg_raises(
        stf.contar_decisoes, [*ALIASES_REMOVIDOS, "base", "paginas", "tamanho_pagina"], "x",
        rotulo="STFScraper.contar_decisoes()",
    )
