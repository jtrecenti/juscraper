"""Filter propagation, empty result and removed aliases for STF contar_decisoes."""

import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.stf.download import BASE_URL, build_payload
from tests._helpers import assert_unknown_kwarg_raises, corpo_json_enviado, load_sample
from tests.stf._collection_helpers import assert_filtros_no_corpo

PESQUISA = "juscraper_probe_zero_hits_xyzqwe"


def _add_no_results(pesquisa, **payload_kwargs) -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("stf", "listar_decisoes/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_payload(pesquisa, tamanho_pagina=0, **payload_kwargs))],
    )


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="token-de-teste")


@responses.activate
def test_todos_os_filtros_chegam_ao_corpo_e_busca_vazia_da_total_zero(stf):
    _add_no_results(
        PESQUISA,
        base="acordaos",
        classe=["Rcl", "ARE"],
        buscar_em="inteiro_teor",
        data_julgamento_inicio="01012024",
        data_julgamento_fim="31122024",
        data_publicacao_inicio="01022024",
        data_publicacao_fim="30112024",
    )

    df = stf.contar_decisoes(
        PESQUISA,
        base="acordaos",
        classe=["Rcl", "ARE"],
        buscar_em="inteiro_teor",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/12/2024",
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="30/11/2024",
    )

    assert len(responses.calls) == 1
    assert df.iloc[0].to_dict() == {"faceta": "total", "valor": None, "n": 0}
    # O matcher deriva do builder; os nomes de campo do Elasticsearch ficam pinados aqui.
    assert_filtros_no_corpo(corpo_json_enviado(responses.calls[0].request), PESQUISA, ["Rcl", "ARE"])


@responses.activate
def test_sem_termo_conta_tudo_com_curinga(stf):
    _add_no_results("*", classe="Rcl")

    stf.contar_decisoes(classe="Rcl")

    assert len(responses.calls) == 1


@pytest.mark.parametrize("parametro", ["tamanho_pagina", "paginas"])
def test_paginacao_nao_e_filtro_de_contagem(stf, parametro):
    with pytest.raises(TypeError, match=f"unexpected keyword argument\\(s\\): '{parametro}'"):
        stf.contar_decisoes(PESQUISA, **{parametro: 10})


@pytest.mark.parametrize("base", ["decisoes", "acordaos"])
@responses.activate
def test_class_filter_reaches_base_and_boolean_facets(stf, base):
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("stf", "listar_decisoes/no_results.json"),
        content_type="application/json",
    )

    stf.contar_decisoes(PESQUISA, base=base, classe="Rcl")

    payload = corpo_json_enviado(responses.calls[0].request)
    class_filter = {"terms": {"processo_classe_processual_unificada_classe_sigla.keyword": ["Rcl"]}}
    facets = {name: agg for name, agg in payload["aggs"].items() if name == "base_agg" or name.startswith("is_")}
    assert "base_agg" in facets
    assert any(name.startswith("is_") for name in facets)
    missing = [
        name for name, agg in facets.items()
        if class_filter not in agg.get("filter", {}).get("bool", {}).get("must", [])
    ]
    assert not missing, f"Facetas sem o filtro de classe: {missing}"


@pytest.mark.parametrize("base", ["decisoes", "acordaos"])
def test_class_filter_preserves_buckets_and_unfiltered_template(base):
    original = build_payload(base=base)
    filtered = build_payload(base=base, classe=["Rcl", "ADI"])
    class_facet = "processo_classe_processual_unificada_classe_sigla_agg"
    class_filter = {"terms": {"processo_classe_processual_unificada_classe_sigla.keyword": ["Rcl", "ADI"]}}

    assert set(filtered["aggs"]) == set(original["aggs"])
    assert filtered["aggs"][class_facet] == original["aggs"][class_facet]
    for name, aggregation in original["aggs"].items():
        if "filters" in aggregation:
            assert filtered["aggs"][name]["aggs"][name] == aggregation
            assert filtered["aggs"][name]["filter"] == {"bool": {"must": [class_filter]}}
    assert build_payload(base=base) == original


@pytest.mark.parametrize("valor", ["inteiroTeor", "numero", "sim", True])
def test_buscar_em_fora_do_portal_levanta_validation_error(stf, valor):
    with pytest.raises(ValidationError, match="buscar_em"):
        stf.contar_decisoes(PESQUISA, buscar_em=valor)


#: Aliases deprecados que saíram na 0.6.0: os de ``pesquisa``, os de datas e
#: ``inteiro_teor`` (hoje ``buscar_em="inteiro_teor"``/``"ementa"``).
_ALIASES_REMOVIDOS = (
    "query", "termo", "data_inicio", "data_fim", "data_julgamento_de", "data_julgamento_ate",
    "data_publicacao_de", "data_publicacao_ate", "inteiro_teor",
)


@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_aliases_removidos_levantam_typeerror(stf, nome_antigo):
    """O alias que saiu na 0.6.0 chega ao schema e levanta ``TypeError``, em vez de ser ignorado."""
    assert_unknown_kwarg_raises(stf.contar_decisoes, nome_antigo, PESQUISA, rotulo="STFScraper.contar_decisoes()")
