"""Falhas de contrato do endpoint e da persistência local, sem rede real."""

import json

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.stf.download import BASE_URL
from tests.stf._collection_helpers import Source, make_rows


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="test", sleep_time=0)


def intercept(source, transform):
    def callback(request):
        status, headers, text = source.respond(request)
        response = json.loads(text)
        transform(json.loads(request.body), response["result"])
        return status, headers, json.dumps(response)

    responses.add_callback(responses.POST, BASE_URL, callback=callback, content_type="application/json")


@pytest.mark.parametrize(
    ("corruption", "mensagem"),
    [
        ("absent", "sem agregação de limites/missing válida"),
        ("count", "Contagem da agregação STF incompatível"),
        ("negative", "Contagem da agregação STF incompatível"),
        ("inverted", "Limites STF invertidos"),
        ("invalid_date", "Limite de data inválido na agregação STF"),
        ("total", "Contagem STF mudou durante a descoberta dos limites"),
    ],
)
@responses.activate
def test_bad_bounds_response_fails_explicitly(stf, monkeypatch, corruption, mensagem):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    source = Source(make_rows(4))

    def corrupt(body, result):
        if "collection_bounds" not in body["aggs"]:
            return
        bounds = result["aggregations"]["collection_bounds"]
        if corruption == "absent":
            result.pop("aggregations")
        elif corruption == "count":
            bounds["doc_count"] = 1
        elif corruption == "negative":
            bounds["missing"]["doc_count"] = -1
        elif corruption == "inverted":
            bounds["lower"], bounds["upper"] = bounds["upper"], bounds["lower"]
        elif corruption == "invalid_date":
            bounds["lower"] = {"value": None}
        else:
            result["hits"]["total"]["value"] += 1

    intercept(source, corrupt)
    with pytest.raises(ValueError, match=mensagem):
        stf.listar_decisoes()


@responses.activate
def test_epoch_bounds_without_formatted_value(stf, monkeypatch):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    source = Source(make_rows(4))

    def remove_format(body, result):
        if "collection_bounds" in body["aggs"]:
            bounds = result["aggregations"]["collection_bounds"]
            bounds["lower"].pop("value_as_string")
            bounds["upper"].pop("value_as_string")

    intercept(source, remove_format)
    assert len(stf.listar_decisoes()) == 4


@pytest.mark.parametrize(
    ("failure", "mensagem"), [("inexact", "exige total exato"), ("short_page", "Página STF incompleta")],
)
@responses.activate
def test_http_inexact_count_or_short_page_never_returns_partial(stf, failure, mensagem):
    source = Source(make_rows(4))

    def change(body, result):
        if failure == "inexact":
            result["hits"]["total"]["relation"] = "gte"
        elif body["size"]:
            result["hits"]["hits"].pop()

    intercept(source, change)
    with pytest.raises(ValueError, match=mensagem):
        stf.listar_decisoes()


@pytest.mark.parametrize("failure", ["parent_count", "missing_grew", "duplicate_across_windows"])
@responses.activate
def test_mutations_across_partitions_fail(stf, monkeypatch, failure):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    source = Source(make_rows(4)).install()
    if failure == "duplicate_across_windows":
        source.rows[1]["id"] = source.rows[0]["id"]
    else:

        def change(body):
            query = body["query"]["function_score"]["query"]["bool"]
            if failure == "missing_grew" and query.get("must_not"):
                source.rows.extend(
                    dict(row, julgamento_data=None, id=f"missing-{i}") for i, row in enumerate(make_rows(3))
                )
            if failure == "parent_count" and len(source.payloads) > 2 and len(query["filter"]) == 1:
                source.rows.pop()

        source.before = change
    with pytest.raises(ValueError, match=r"Contagem|sem data|duplicados"):
        stf.listar_decisoes()


@pytest.mark.parametrize("paginas", [10**9, range(1, 10**9), range(1, 10**9, 3)])
@pytest.mark.parametrize("tamanho", [1, 249, 250])
@responses.activate
def test_paginacao_excessiva_falha_antes_de_materializar(stf, mocker, tmp_path, paginas, tamanho):
    materializar = mocker.patch(
        "juscraper.courts.stf._coleta.list",
        create=True,
        side_effect=AssertionError("Seleção inválida não deve ser materializada."),
    )
    diretorio = tmp_path / "checkpoint"
    with pytest.raises(ValueError, match="10000 primeiros registros"):
        stf.listar_decisoes(paginas=paginas, tamanho_pagina=tamanho, retomada=diretorio)
    materializar.assert_not_called()
    assert not responses.calls
    assert not diretorio.exists()


@pytest.mark.parametrize(
    ("paginas", "tamanho", "inicio", "fim"),
    [(range(40, 41), 250, 9750, 10000), (range(41, 42), 249, 9960, 10000), (range(2, 10**9, 10**9), 2, 2, 4)],
)
@responses.activate
def test_range_valido_preserva_ultima_pagina_e_passo(stf, paginas, tamanho, inicio, fim):
    fonte = Source(make_rows(10001)).install()

    resultado = stf.listar_decisoes(paginas=paginas, tamanho_pagina=tamanho)

    assert resultado.id.tolist() == [registro["id"] for registro in fonte.rows[inicio:fim]]
    corpos = [corpo for corpo in fonte.payloads if corpo["size"]]
    assert len(corpos) == 1
    assert (corpos[0]["from"], corpos[0]["size"]) == (inicio, fim - inicio)


@responses.activate
def test_pagina_repetida_baixada_uma_vez_na_ordem_pedida(stf):
    """Como nos demais raspadores, a página repetida sai uma vez só, sem ``ValueError``."""
    fonte = Source(make_rows(5)).install()

    resultado = stf.listar_decisoes(paginas=[2, 1, 2], tamanho_pagina=2)

    assert resultado.id.tolist() == [registro["id"] for registro in fonte.rows[2:4] + fonte.rows[0:2]]
    assert [corpo["from"] for corpo in fonte.payloads if corpo["size"]] == [2, 0]


@responses.activate
def test_pagina_alem_do_total_vai_para_o_log_sem_requisicao(stf, caplog):
    """A contagem vem antes das páginas: a pedida além do total não é requisitada."""
    fonte = Source(make_rows(5)).install()

    with caplog.at_level("WARNING", logger="juscraper.stf"):
        resultado = stf.listar_decisoes(paginas=[3, 9], tamanho_pagina=2)

    assert resultado.id.tolist() == [fonte.rows[4]["id"]]
    assert [corpo["from"] for corpo in fonte.payloads if corpo["size"]] == [4]
    assert "STF: página 9 fora do intervalo 1-3" in caplog.text


@responses.activate
def test_busca_vazia_com_paginas_nao_avisa_pagina_fora(stf, caplog):
    """Sem resultados não há página a pedir: nada de "página 1 fora do intervalo 1-0"."""
    fonte = Source([]).install()

    with caplog.at_level("WARNING", logger="juscraper.stf"):
        resultado = stf.listar_decisoes(paginas=1, tamanho_pagina=2)

    assert resultado.empty
    assert len(fonte.payloads) == 1  # a página pedida já traz o total 0
    assert "fora do intervalo" not in caplog.text


@pytest.mark.parametrize("kwargs", [{"tamanho_pagina": 251}, {"retomada": []}])
@responses.activate
def test_invalid_input_fails_before_request(stf, kwargs):
    with pytest.raises((ValueError, ValidationError)):
        stf.listar_decisoes(**kwargs)
    assert not responses.calls
