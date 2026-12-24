"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

import functools
import json
from datetime import date, datetime

import responses

from juscraper.courts.tjpb import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample
from tests.tjpb._helpers import add_get_classes

TETO = 10

HOJE = "2026-11-29"


@functools.cache
def _hits() -> list[dict]:
    amostras = ("results_normal_page_01", "results_normal_page_02", "filtro_data")
    por_id = {
        hit["_id"]: hit for nome in amostras for hit in json.loads(load_sample("tjpb", f"cjsg/{nome}.json"))["hits"]
    }
    return list(por_id.values())


def _data(texto: str) -> date:
    return datetime.strptime(texto, "%d/%m/%Y").date()  # noqa: DTZ007 - data sem hora


def _portal(mocker):
    """Registra o portal de mentira e entrega o estado com os payloads recebidos.

    ``portal.falhar`` recebe um predicado do filtro: o pedido que o satisfaz cai sem resposta.
    """
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        payload = json.loads(request.body)
        filtro = payload["jurisprudencia"]
        estado.receber(payload, filtro)
        if payload["page"] * download.RESULTS_PER_PAGE > TETO:
            return (500, {}, "Whoops, looks like something went wrong.")
        # ``_data`` levanta com a data em ISO, como a API, que responde HTTP 500.
        inicio = _data(filtro["dt_inicio"]) if filtro["dt_inicio"] else date.min
        fim = _data(filtro["dt_fim"]) if filtro["dt_fim"] else date.max
        hits = [hit for hit in _hits() if inicio <= _data(hit["dt_ementa"]) <= fim]
        comeco = (payload["page"] - 1) * download.RESULTS_PER_PAGE
        corpo = {"total": len(hits), "hits": hits[comeco : comeco + download.RESULTS_PER_PAGE]}
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    with responses.mock:
        add_get_classes()
        responses.add_callback(responses.POST, download.SEARCH_URL, callback=responder)
        yield estado


AUTO_CHUNK = CasoAutoChunk(
    "tjpb",
    _portal,
    "data_julgamento",
    datas=lambda payload: (_data(payload["jurisprudencia"]["dt_inicio"]), _data(payload["jurisprudencia"]["dt_fim"])),
    janela=({"data_julgamento_inicio": "2024-01-01", "data_julgamento_fim": "31/12/2025"}, 14),
    teto=({}, "o portal só entrega a primeira página;", 10, 1),
    falha=(
        lambda filtro: filtro["dt_inicio"] == "01/01/2022" and filtro["dt_fim"] != "31/12/2025",
        {"data_julgamento_inicio": "01/01/2022", "data_julgamento_fim": "31/12/2025"},
        18,
    ),
)
