"""``parse_datajud_api_response``: a resposta do Elasticsearch vira o DataFrame de ``listar_processos``."""
import json

import pytest

from juscraper.aggregators.datajud.parse import parse_datajud_api_response
from tests._helpers import load_sample


def _single_page() -> dict:
    resposta: dict = json.loads(load_sample("datajud", "listar_processos/single_page.json"))
    return resposta


@pytest.mark.parametrize(
    "resposta",
    [
        pytest.param(None, id="none"),
        pytest.param(json.loads(load_sample("datajud", "listar_processos/no_results.json")), id="hits-vazio"),
    ],
)
def test_sem_resultado_vira_tabela_vazia_com_a_coluna_garantida(resposta):
    df = parse_datajud_api_response(resposta)

    assert df.empty
    assert df.columns.tolist() == ["numeroProcesso"]


@pytest.mark.parametrize(
    "resposta",
    # ``hits`` que não é objeto levantava ``AttributeError`` (``[].get``), fora do que a docstring promete.
    [{}, {"hits": {}}, {"hits": {"hits": "texto"}}, {"hits": []}, {"hits": None}, {"hits": "texto"}],
)
def test_hits_ausente_ou_fora_do_formato_levanta(resposta):
    with pytest.raises(TypeError, match=r"^Campo 'hits\.hits' da resposta DataJud deve ser uma lista\.$"):
        parse_datajud_api_response(resposta)


@pytest.mark.parametrize("resposta", [[], "erro"])
def test_resposta_que_nao_e_objeto_levanta(resposta):
    with pytest.raises(TypeError, match=r"^Resposta DataJud deve ser um objeto JSON\.$"):
        parse_datajud_api_response(resposta)


@pytest.mark.parametrize(
    ("hit", "erro", "mensagem"),
    [
        ({"_id": "TJSP_123"}, ValueError, r"^Hit sem campo '_source': TJSP_123$"),
        ({}, ValueError, r"^Hit sem campo '_source': N/A$"),
        ({"_id": "TJSP_123", "_source": "texto"}, TypeError, r"^Campo '_source' do hit TJSP_123 deve ser um objeto\.$"),
        ({"_source": ["lista"]}, TypeError, r"^Campo '_source' do hit N/A deve ser um objeto\.$"),
        ("texto", TypeError, r"^Item de 'hits\.hits' da resposta DataJud deve ser um objeto: 'texto'\.$"),
    ],
)
def test_hit_sem_source_objeto_levanta_com_o_id(hit, erro, mensagem):
    resposta = _single_page()
    resposta["hits"]["hits"].append(hit)

    with pytest.raises(erro, match=mensagem):
        parse_datajud_api_response(resposta)


def test_cada_hit_vira_uma_linha_com_o_source_como_veio():
    resposta = _single_page()

    df = parse_datajud_api_response(resposta)

    assert df.to_dict("records") == [hit["_source"] for hit in resposta["hits"]["hits"]]


def _com_movs() -> dict:
    """``single_page_com_movs.json``: o processo do ``single_page.json`` capturado com ``mostrar_movs=True``."""
    resposta: dict = json.loads(load_sample("datajud", "listar_processos/single_page_com_movs.json"))
    return resposta


def _movimentos_do_sample() -> list[list[dict]]:
    movimentos = [hit["_source"]["movimentos"] for hit in _com_movs()["hits"]["hits"]]
    assert movimentos, "o sample precisa trazer hits"
    assert all(movimentos), "o sample precisa trazer movimentos em cada hit"
    return movimentos


@pytest.mark.parametrize("kwargs", [pytest.param({}, id="default"), pytest.param({"mostrar_movs": True}, id="true")])
def test_mostrar_movs_mantem_as_movimentacoes(kwargs):
    df = parse_datajud_api_response(_com_movs(), **kwargs)

    assert df["movimentos"].tolist() == _movimentos_do_sample()


def test_sem_mostrar_movs_tira_as_duas_chaves_de_movimentacao():
    resposta = _com_movs()
    source = resposta["hits"]["hits"][0]["_source"]
    # A API pública atual só devolve ``movimentos``; ``movimentacoes`` é o nome
    # antigo, que o parser também tira. Ele recebe a mesma lista real.
    source["movimentacoes"] = source["movimentos"]

    df = parse_datajud_api_response(resposta, mostrar_movs=False)

    assert df.columns.tolist() == [c for c in source if c not in {"movimentos", "movimentacoes"}]
    assert [source["movimentos"]] == _movimentos_do_sample()  # o original fica intacto
