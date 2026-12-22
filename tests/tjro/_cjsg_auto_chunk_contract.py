"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

import json
from datetime import date

import responses

from juscraper.courts.tjro import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample

TETO = 10


def _hits() -> list[dict]:
    paginas = [json.loads(load_sample("tjro", f"cjsg/results_normal_page_0{n}.json")) for n in (1, 2)]
    return [hit for pagina in paginas for hit in pagina["hits"]["hits"]]


HOJE = "2026-11-16"


def _portal(mocker):
    """Registra o portal de mentira e entrega o estado com os payloads recebidos.

    ``portal.falhar`` recebe um predicado do payload: o pedido que o satisfaz cai sem resposta.
    """
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        payload = json.loads(request.body)
        estado.receber(payload)
        if payload["from"] + payload["size"] > TETO:
            return (500, {}, "")
        campos = payload["fields"]
        inicio, fim = campos.get("dtjulgamento_inicio", "0000"), campos.get("dtjulgamento_fim", "9999")
        hits = [hit for hit in _hits() if inicio <= hit["_source"]["dtjulgamento"] <= fim]
        pagina = hits[payload["from"] : payload["from"] + payload["size"]]
        corpo = {"hits": {"total": {"value": len(hits), "relation": "eq"}, "hits": pagina}}
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    with responses.RequestsMock() as rsps:
        rsps.add_callback(responses.POST, download.BASE_URL, callback=responder)
        yield estado


AUTO_CHUNK = CasoAutoChunk(
    "tjro",
    _portal,
    "data_julgamento",
    datas=lambda payload: (
        date.fromisoformat(payload["fields"]["dtjulgamento_inicio"]),
        date.fromisoformat(payload["fields"]["dtjulgamento_fim"]),
    ),
    janela=({"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "31/12/2025"}, 15),
    teto=({}, "o portal só entrega a primeira página;", 10, 1),
    falha=(
        lambda payload: (
            payload["fields"]["dtjulgamento_inicio"] == "2024-01-01" and payload["fields"]["dtjulgamento_fim"] < "2026"
        ),
        {"data_julgamento_inicio": "01/01/2024", "data_julgamento_fim": "31/12/2026"},
        19,
    ),
)
