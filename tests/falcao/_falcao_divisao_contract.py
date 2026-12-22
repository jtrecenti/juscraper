"""O que outros testes usam de ``test_falcao_divisao_contract.py``, fora dele para não os acoplar."""

import json
from collections.abc import Callable
from datetime import date
from urllib.parse import parse_qs, urlparse

import responses

from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import SEARCH_URL
from tests.falcao._falcao_contract import RECUSA_ALEM_DO_ALCANCE, _sample, alcance_do_backend

_TETO = 20  # onde a contagem para nos contratos; no backend, 10000


_ALCANCE = 10  # quantos documentos o backend entrega nos contratos; no backend, 200


_POR_PAGINA = 5


_INICIO, _FIM = "2024-01-01", "2024-01-04"


# A busca de quase todos os contratos: de 01 a 04/01/2024, com 5 documentos por página.
_JANELA = {"tamanho_pagina": _POR_PAGINA, "data_juntada_inicio": _INICIO, "data_juntada_fim": _FIM}


def reduzir_tetos(monkeypatch) -> None:
    """Os limites do backend reduzidos para os contratos: entrega 10 documentos e conta até 20."""
    monkeypatch.setattr(falcao_client, "_ALCANCE", _ALCANCE)
    monkeypatch.setattr(falcao_client, "_TETO_DA_CONTAGEM", _TETO)


def _consulta(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def _registrar(totais: dict[tuple[str | None, str | None], int], data_fora: str | None = None) -> Callable:
    """Responde a cada janela de data com o total de ``totais`` e documentos juntados no primeiro dia dela.

    A chave é o par (``dataInicio``, ``dataFim``) enviado; ``(None, None)`` é a
    busca sem data, e a janela fora de ``totais`` responde 404. Os documentos de cada página são próprios dela (o
    ``idDocumentoAcordao`` muda), e a última página da janela traz o resto do
    total. A página que começa depois do alcance (:func:`alcance_do_backend`, lido a cada pedido) recebe o 403
    real do backend. ``data_fora`` troca a data dos documentos por ela, como faria o
    backend que ignora o filtro. Devolve o callback registrado.
    """
    modelo = _sample("acordaos")["documentos"][0]

    def responder(request):
        consulta = _consulta(request.url)
        janela = (consulta.get("dataInicio"), consulta.get("dataFim"))
        pagina, por_pagina = int(consulta["page"]) + 1, int(consulta["size"])
        if janela not in totais:
            return 404, {}, ""
        anteriores = (pagina - 1) * por_pagina
        if anteriores >= alcance_do_backend():
            return 403, {"Content-Type": "application/json"}, RECUSA_ALEM_DO_ALCANCE
        total = totais[janela]
        n_docs = max(0, min(por_pagina, min(total, alcance_do_backend()) - anteriores))
        dia = data_fora or janela[0] or _INICIO
        juntada = date.fromisoformat(dia).strftime("%d/%m/%Y")
        documentos = [
            {**modelo, "idDocumentoAcordao": f"{janela}-{pagina}-{i}", "dataJuntada": juntada}
            for i in range(n_docs)
        ]
        corpo = {"documentos": documentos, "quantidadeTotal": total, "temasTopFive": []}
        return 200, {"Content-Type": "application/json"}, json.dumps(corpo)

    responses.add_callback(responses.GET, SEARCH_URL, callback=responder)
    return responder


def _registrar_dia_que_falha_na_pagina_2(dia: str) -> None:
    """O dia ``dia`` no teto, com 404 na página 2 e as outras respondidas por :func:`_registrar`."""
    responder = _registrar({(dia, dia): _TETO})
    responses.reset()
    responses.add_callback(
        responses.GET,
        SEARCH_URL,
        callback=lambda request: (404, {}, "") if _consulta(str(request.url))["page"] == "1" else responder(request),
    )


def _metades() -> dict[tuple[str | None, str | None], int]:
    """A busca de 01 a 04/01/2024 no teto, e as duas metades com 10 documentos cada."""
    return {(_INICIO, _FIM): _TETO, ("2024-01-01", "2024-01-02"): 10, ("2024-01-03", "2024-01-04"): 10}
