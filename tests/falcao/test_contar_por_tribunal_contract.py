"""Contrato do ``contar_por_tribunal`` do Falcão: a querystring, a tabela e as respostas que não fecham."""
from __future__ import annotations

import json
from copy import deepcopy
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.falcao.download import FILTROS_URL
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import load_sample

NOVEMBRO = {"data_juntada_inicio": "01/11/2026", "data_juntada_fim": "30/11/2026"}


@pytest.fixture
def resposta() -> Any:
    return json.loads(load_sample("falcao", "contar_por_tribunal/acordaos_nov_2026.json"))


@pytest.fixture
def falcao() -> Any:
    return jus.scraper("falcao", sleep_time=0)


def _params_enviados() -> dict[str, str]:
    query = urlparse(str(responses.calls[-1].request.url)).query
    params = {chave: valor for chave, [valor] in parse_qs(query, keep_blank_values=True).items()}
    del params["sessionId"]
    return params


@responses.activate
def test_uma_linha_por_tribunal_com_o_zero_de_quem_parou(falcao, resposta):
    responses.get(FILTROS_URL, json=resposta)

    df = falcao.contar_por_tribunal(**NOVEMBRO)

    assert list(df.columns) == ["tribunal", "n"]
    assert len(responses.calls) == 1
    assert _params_enviados() == {
        "texto": "", "colecao": "acordaos", "dataInicio": "2026-11-01", "dataFim": "2026-11-30",
    }
    contagem = df.set_index("tribunal")["n"]
    assert sorted(contagem[contagem == 0].index) == ["TRT14", "TRT16"]
    [total] = [
        item["quantidade"]
        for lista in resposta["filtrosDisponiveis"] if lista["nomeDoFiltro"] == "colecao"
        for item in lista["valoresFiltro"] if item["valor"] == "acordaos"
    ]
    assert contagem.sum() == total > 10_000


@responses.activate
def test_termo_colecao_e_so_o_fim(falcao, resposta):
    for lista in resposta["filtrosDisponiveis"]:
        if lista["nomeDoFiltro"] == "colecao":
            for item in lista["valoresFiltro"]:
                item["valor"] = {"acordaos": "sentencas", "sentencas": "acordaos"}.get(item["valor"], item["valor"])
    responses.get(FILTROS_URL, json=resposta)

    falcao.contar_por_tribunal("dano moral", colecao="sentencas", data_juntada_fim="2020-12-31")

    # O backend recusa ``dataFim`` sozinho: vai o piso, como na listagem.
    assert _params_enviados() == {
        "texto": "dano moral", "colecao": "sentencas", "dataInicio": "1900-01-01", "dataFim": "2020-12-31",
    }


def _sem_a_lista(resposta: Any) -> None:
    resposta["filtrosDisponiveis"] = [
        lista for lista in resposta["filtrosDisponiveis"] if lista["nomeDoFiltro"] != "tribunal"
    ]


def _sem_um_tribunal(resposta: Any) -> None:
    for lista in resposta["filtrosDisponiveis"]:
        if lista["nomeDoFiltro"] == "tribunal":
            lista["valoresFiltro"] = [item for item in lista["valoresFiltro"] if item["valor"] != "TST"]


@pytest.mark.parametrize(
    ("estragar", "mensagem"),
    [(_sem_a_lista, "sem a lista de tribunais"), (_sem_um_tribunal, "os tribunais somam")],
)
@responses.activate
def test_resposta_que_nao_fecha_levanta(falcao, resposta, estragar, mensagem):
    estragada = deepcopy(resposta)
    estragar(estragada)
    responses.get(FILTROS_URL, json=estragada)

    with pytest.raises(PaginaInesperadaError, match=mensagem):
        falcao.contar_por_tribunal(**NOVEMBRO)


@pytest.mark.parametrize(
    ("filtros", "erro", "mensagem"),
    [
        ({"colecao": "acordao"}, ValidationError, "colecao invalida"),
        ({"colecao": "precedentes", **NOVEMBRO}, ValidationError, "não têm data de juntada"),
        ({"data_juntada_fim": "1899-12-31"}, ValidationError, "anterior a 1900-01-01"),
        ({"tribunais": "TRT1"}, TypeError, "tribunais"),
    ],
)
@responses.activate
def test_filtro_invalido_nao_faz_pedido(falcao, filtros, erro, mensagem):
    with pytest.raises(erro, match=mensagem):
        falcao.contar_por_tribunal(**filtros)
    assert not responses.calls
