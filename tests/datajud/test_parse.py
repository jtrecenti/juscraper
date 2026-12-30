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


#: As colunas dos dicionários abertos, por chave (#12).
_ABERTOS = {
    "classe": {"nome": "classe", "codigo": "classe_codigo"},
    "orgaoJulgador": {
        "nome": "orgao_julgador",
        "codigo": "orgao_julgador_codigo",
        "codigoMunicipioIBGE": "orgao_julgador_codigo_municipio_ibge",
    },
}


def _linha(source: dict) -> dict:
    """O ``_source`` como linha: o número em ``processo``, no formato CNJ, e ``classe`` e ``orgaoJulgador`` abertos."""
    linha: dict = {}
    for chave, valor in source.items():
        if chave == "numeroProcesso":
            linha["processo"] = format_cnj(valor)
        elif chave in _ABERTOS:
            linha.update({coluna: valor.get(campo) for campo, coluna in _ABERTOS[chave].items()})
        else:
            linha[chave] = valor
    return linha


def test_cada_hit_vira_uma_linha_com_o_numero_a_classe_e_o_orgao_nos_nomes_dos_tribunais():
    """Os nomes e o formato dos tribunais, para a junção (#12); o resto do ``_source`` como veio.

    O número sai com a máscara, e a classe e o órgão, em texto, com o código ao lado.
    """
    resposta = _single_page()
    sources = [hit["_source"] for hit in resposta["hits"]["hits"]]

    df = parse_datajud_api_response(resposta, mostrar_movs=False)

    assert df.columns.tolist() == list(_linha(sources[0]))
    assert df.to_dict("records") == [_linha(source) for source in sources]


def test_classe_que_nao_e_dicionario_sai_na_coluna_do_nome():
    resposta = _single_page()
    resposta["hits"]["hits"][0]["_source"]["classe"] = "Procedimento Comum Cível"

    df = parse_datajud_api_response(resposta)

    assert df[["classe", "classe_codigo"]].iloc[0].tolist() == ["Procedimento Comum Cível", None]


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
    assert df.columns.tolist() == [c for c in _linha(source) if c not in {"movimentos", "movimentacoes"}]
    assert resposta == original
