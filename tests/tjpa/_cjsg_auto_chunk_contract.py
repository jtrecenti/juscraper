"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

import functools
import json
from datetime import date

import responses

from juscraper.courts.tjpa import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample

TETO = 10

HOJE = "2026-12-01"


@functools.cache
def _decisoes() -> tuple[dict, ...]:
    paginas = [json.loads(load_sample("tjpa", f"cjsg/datas_variadas_page_0{n}.json")) for n in (1, 2)]
    return tuple(item for pagina in paginas for item in pagina["data"]["content"])


def _corpo(payload: dict) -> dict:
    """A resposta do BFF: a contagem para no teto, com os sinais que ele manda acima dele."""
    inicio = payload.get("dataJulgamentoInicio", "0000")
    fim = payload.get("dataJulgamentoFim", "9999")
    na_janela = [item for item in _decisoes() if inicio <= item["datajulgamento"] <= fim]
    excedeu = len(na_janela) > TETO
    servidos = na_janela[:TETO]
    corte = payload["page"] * payload["size"]
    return {
        "message": "Sucesso",
        "data": {
            "totalElements": len(servidos),
            "totalPages": -(-len(servidos) // payload["size"]),
            "content": servidos[corte : corte + payload["size"]],
            "excedeuLimiteTecnico": True if excedeu else None,
            "limiteMaximo": TETO if excedeu else None,
        },
    }


def _portal(mocker):
    """Registra o portal de mentira e entrega o estado com os payloads recebidos."""
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        payload = json.loads(request.body)
        estado.receber(payload)
        return (200, {"Content-Type": "application/json"}, json.dumps(_corpo(payload)))

    with responses.RequestsMock() as rsps:
        rsps.add_callback(responses.POST, download.BASE_URL, callback=responder)
        yield estado


AUTO_CHUNK = CasoAutoChunk(
    "tjpa",
    _portal,
    "data_julgamento",
    datas=lambda payload: (
        date.fromisoformat(payload["dataJulgamentoInicio"]),
        date.fromisoformat(payload["dataJulgamentoFim"]),
    ),
    # 43 decisões de 01/10 a 31/12/2024, acima do teto.
    janela=({"data_julgamento_inicio": "01/10/2024", "data_julgamento_fim": "31/12/2024"}, 43),
    teto=({}, "TJPA: a contagem parou no teto de 10 resultados", 10, 1),
    falha=(
        lambda payload: payload.get("dataJulgamentoFim", "9999") < "2024-09-01",
        {"data_julgamento_inicio": "01/01/2024", "data_julgamento_fim": "31/12/2024"},
        50,
    ),
)
