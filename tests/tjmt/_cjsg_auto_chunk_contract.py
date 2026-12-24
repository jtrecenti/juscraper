"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

import functools
import json
from datetime import date
from urllib.parse import parse_qs, urlparse

import responses

from juscraper.courts.tjmt import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample
from tests.tjmt._cjsg_contract import API_URL

TETO = 10

HOJE = "2025-03-31"


@functools.cache
def _resultados() -> list[dict]:
    resultados: list[dict] = json.loads(load_sample("tjmt", "cjsg/janela_publicacao.json"))["value"]["resultados"]
    return resultados


def _portal(mocker):
    """Registra o portal de mentira; entrega o estado com as consultas recebidas.

    ``portal.falhar`` recebe um predicado dos parâmetros: a consulta que o satisfaz cai sem resposta.
    """
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        params = {chave: valores[0] for chave, valores in parse_qs(urlparse(request.url).query).items()}
        estado.receber(params)
        indice, tamanho = int(params["indicePagina"]), int(params["quantidadePagina"])
        if (indice + 1) * tamanho > TETO:
            return (500, {}, "")
        inicio = params.get("periodoDataDe", "0000")
        fim = params.get("periodoDataAte", "9999")
        achados = [item for item in _resultados() if inicio <= item["dataPublicacao"][:10] <= fim[:10]]
        corpo = {
            "success": True,
            "errorMessage": None,
            "value": {
                "resultados": achados[indice * tamanho : (indice + 1) * tamanho],
                "countAcordaoDocumento": len(achados),
                "countDecisaoMonocratica": 0,
            },
        }
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    with responses.mock:
        responses.add_callback(responses.GET, API_URL, callback=responder)
        yield estado


AUTO_CHUNK = CasoAutoChunk(
    "tjmt",
    _portal,
    "data_publicacao",
    datas=lambda params: (
        date.fromisoformat(params["periodoDataDe"]),
        date.fromisoformat(params["periodoDataAte"][:10]),
    ),
    janela=({"data_publicacao_inicio": "13/03/2025", "data_publicacao_fim": "18/03/2025"}, 16),
    teto=({}, "o portal só entrega a primeira página;", 10, 1),
    falha=(
        lambda params: params.get("periodoDataAte", "")[:10] == "2025-03-13",
        {"data_publicacao_inicio": "01/03/2025", "data_publicacao_fim": "31/03/2025"},
        20,
    ),
)
