"""``parse_datajud_api_response``: a resposta do Elasticsearch vira o DataFrame de ``listar_processos``."""
import copy
import json

import pytest

from juscraper.aggregators.datajud.parse import parse_datajud_api_response
from juscraper.common.cnj import format_cnj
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
    assert df.columns.tolist() == ["processo"]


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


def _colunas(source: dict) -> list[str]:
    """As chaves do ``_source`` na ordem dele, com ``processo`` no lugar de ``numeroProcesso``."""
    return ["processo" if chave == "numeroProcesso" else chave for chave in source]


def test_cada_hit_vira_uma_linha_com_o_source_e_o_numero_em_processo_no_formato_cnj():
    """O nome e o formato do número dos tribunais, para a junção (#12); o resto do ``_source`` como veio."""
    resposta = _single_page()
    sources = [hit["_source"] for hit in resposta["hits"]["hits"]]

    df = parse_datajud_api_response(resposta)

    assert df.columns.tolist() == _colunas(sources[0])
    assert df["processo"].tolist() == [format_cnj(source["numeroProcesso"]) for source in sources]
    assert df.drop(columns="processo").to_dict("records") == [
        {chave: valor for chave, valor in source.items() if chave != "numeroProcesso"} for source in sources
    ]


@pytest.mark.parametrize("numero", ["123", "", None])
def test_numero_sem_20_digitos_sai_como_veio(numero):
    resposta = _single_page()
    resposta["hits"]["hits"][0]["_source"]["numeroProcesso"] = numero

    df = parse_datajud_api_response(resposta)

    assert df["processo"].iloc[0] == numero


def _com_movs() -> dict:
    """``single_page_com_movs.json``: o processo do ``single_page.json`` capturado com ``mostrar_movs=True``.

    A API pública atual só devolve ``movimentos``; ``movimentacoes`` é o nome
    antigo, que o parser trata igual. Ele recebe a primeira movimentação real,
    uma lista diferente, para cada chave ser conferida por si.
    """
    resposta: dict = json.loads(load_sample("datajud", "listar_processos/single_page_com_movs.json"))
    for hit in resposta["hits"]["hits"]:
        hit["_source"]["movimentacoes"] = hit["_source"]["movimentos"][:1]
    return resposta


@pytest.mark.parametrize("kwargs", [pytest.param({}, id="default"), pytest.param({"mostrar_movs": True}, id="true")])
def test_mostrar_movs_mantem_as_movimentacoes(kwargs):
    resposta = _com_movs()
    sources = [hit["_source"] for hit in resposta["hits"]["hits"]]

    df = parse_datajud_api_response(resposta, **kwargs)

    assert all(source["movimentos"] for source in sources)
    assert df["movimentos"].tolist() == [source["movimentos"] for source in sources]
    assert df["movimentacoes"].tolist() == [source["movimentacoes"] for source in sources]


def test_sem_mostrar_movs_tira_as_duas_chaves_de_movimentacao():
    resposta = _com_movs()
    original = copy.deepcopy(resposta)

    df = parse_datajud_api_response(resposta, mostrar_movs=False)

    source = resposta["hits"]["hits"][0]["_source"]
    assert df.columns.tolist() == [c for c in _colunas(source) if c not in {"movimentos", "movimentacoes"}]
    assert resposta == original
