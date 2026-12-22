"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

import json
from datetime import date

import responses

from juscraper.courts.tjba import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample

TETO = 15

POR_PAGINA = 5


def _decisoes() -> list[dict]:
    paginas = [json.loads(load_sample("tjba", f"cjsg/results_normal_page_0{n}.json")) for n in (1, 2)]
    decisoes = [decisao for pagina in paginas for decisao in pagina["data"]["filter"]["decisoes"]]
    return sorted(decisoes, key=lambda decisao: decisao["dataPublicacao"], reverse=True)


HOJE = "2026-11-16"


def _portal(mocker):
    """Registra o portal de mentira e entrega o estado com as variáveis GraphQL recebidas.

    ``portal.falhar`` recebe um predicado do ``decisaoFilter``: o pedido que o satisfaz cai sem resposta.
    """
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        variaveis = json.loads(request.body)["variables"]
        estado.receber(variaveis, variaveis["decisaoFilter"])
        if (variaveis["pageNumber"] + 1) * variaveis["itemsPerPage"] > TETO:
            return (200, {}, json.dumps({"data": None, "errors": [{"message": "Internal Server Error(s)"}]}))
        filtro = variaveis["decisaoFilter"]
        inicio, fim = filtro["dataInicial"][:10], filtro.get("dataFinal", "9999")[:10]
        decisoes = [d for d in _decisoes() if inicio <= d["dataPublicacao"][:10] <= fim]
        corte = variaveis["pageNumber"] * variaveis["itemsPerPage"]
        corpo = {
            "data": {
                "filter": {
                    "decisoes": decisoes[corte : corte + variaveis["itemsPerPage"]],
                    "pageCount": -(-len(decisoes) // variaveis["itemsPerPage"]),
                    "itemCount": len(decisoes),
                }
            }
        }
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    with responses.RequestsMock() as rsps:
        rsps.add_callback(responses.POST, download.GRAPHQL_URL, callback=responder)
        yield estado


AUTO_CHUNK = CasoAutoChunk(
    "tjba",
    _portal,
    "data_publicacao",
    datas=lambda variaveis: (
        date.fromisoformat(variaveis["decisaoFilter"]["dataInicial"][:10]),
        date.fromisoformat(variaveis["decisaoFilter"]["dataFinal"][:10]),
    ),
    janela=None,
    teto=({"tamanho_pagina": POR_PAGINA}, "o portal só entrega as 3 primeiras", 15, 3),
    # O dia 29 sozinho passa do teto e cai; o 30 fica.
    falha=(
        lambda filtro: filtro["dataInicial"][:10] == filtro.get("dataFinal", "")[:10] == "2025-12-29",
        {"tamanho_pagina": POR_PAGINA},
        16,
    ),
)
