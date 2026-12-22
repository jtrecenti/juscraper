"""O que outros testes usam de ``test_falcao_contract.py``, fora dele para não os acoplar."""

import itertools
import json
from typing import cast
from urllib.parse import parse_qs, urlparse

import responses

from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import SEARCH_URL
from tests._helpers import load_sample, query_param_subset_matcher, urls_enviadas

AVISO_DE_ORDEM = "A ordem de relevância do Falcao"


def _sample(colecao: str, cenario: str = "normal") -> dict:
    return cast(dict, json.loads(load_sample("falcao", f"pesquisa/{colecao}_{cenario}.json")))


def _documentos_da_pagina(documentos: list[dict], pagina: int, n: int | None = None) -> list[dict]:
    """Os documentos do sample, próprios da ``pagina`` (1-based), repetidos até ``n``.

    A conferência recusa a página que repete outra, e o mesmo sample servido
    em todas as páginas seria uma. A partir da página 2, o ``score`` (campo
    de todas as coleções, fora das colunas canônicas) muda; a página 1 é o
    sample sem mudança. Com ``n`` maior que o sample (capturado com 5 por
    página), os documentos se repetem, com ``score`` próprio, até ``n``.
    """
    n = len(documentos) if n is None else n
    return [
        doc if pagina == 1 and indice < len(documentos) else {**doc, "score": f"{doc.get('score')}-p{pagina}-{indice}"}
        for indice, doc in zip(range(n), itertools.cycle(documentos), strict=False)
    ]


#: O ``tamanho_pagina`` padrão do Falcao: o mock serve páginas cheias nele (o sample traz 5 documentos).
TAMANHO_PADRAO = 10


#: O corpo real do 403 com que o backend recusa a página além do 200º documento (captura de 05/12/2026).
RECUSA_ALEM_DO_ALCANCE = load_sample("falcao", "pesquisa/erro_403_alem_de_200_documentos.json")


def alcance_do_backend() -> int:
    """Quantos documentos o backend simulado entrega: o ``_ALCANCE`` do client, que os contratos podem reduzir."""
    return falcao_client._ALCANCE  # noqa: SLF001 - o mock segue o limite do client, lido a cada pedido


def _n_do_portal(total: object, tamanho: int, pagina: int) -> int | None:
    """Quantos documentos o portal serve na ``pagina``: cheia até a última, que leva o resto.

    A página 1 de uma busca de várias páginas tem de vir cheia
    (``exigir_pagina_cheia``). ``None`` (o sample como veio) além do total e
    com a contagem que não é inteiro.
    """
    if not isinstance(total, int) or total <= (pagina - 1) * tamanho:
        return None
    return min(tamanho, total - (pagina - 1) * tamanho)


def _register(amostra: str = "acordaos", cenario: str = "normal", *, total: int | None = None,
              pagina: int | None = None, **params):
    """Registra o endpoint devolvendo o sample da colecao ``amostra``.

    ``total`` sobrescreve ``quantidadeTotal`` para controlar quantas paginas
    o client enxerga (default: so os documentos do sample, uma pagina).
    ``pagina`` (1-based) e ``params`` viram matcher da querystring, para que
    cada pagina so responda a requisicao certa. Cada pagina requisitada
    recebe documentos proprios (:func:`_documentos_da_pagina`); a que começa
    depois do 200º documento recebe o 403 real do backend.
    """
    body = _sample(amostra, cenario)
    body["quantidadeTotal"] = len(body["documentos"]) if total is None else total
    esperado = {k: str(v) for k, v in params.items()}
    if pagina is not None:
        esperado["page"] = str(pagina - 1)
    matchers = [query_param_subset_matcher(esperado)] if esperado else []

    def responder(request):
        query = parse_qs(urlparse(request.url).query)
        pedida, tamanho = int(query["page"][0]) + 1, int(query["size"][0])
        if (pedida - 1) * tamanho >= alcance_do_backend():
            return 403, {"Content-Type": "application/json"}, RECUSA_ALEM_DO_ALCANCE
        n = _n_do_portal(body["quantidadeTotal"], tamanho, pedida)
        pagina_body = {**body, "documentos": _documentos_da_pagina(body["documentos"], pedida, n)}
        return 200, {"Content-Type": "application/json"}, json.dumps(pagina_body)

    responses.add_callback(responses.GET, SEARCH_URL, callback=responder, match=matchers)


def _paginas_pedidas() -> list[int]:
    return [int(parse_qs(urlparse(url).query)["page"][0]) + 1 for url in urls_enviadas()]


# Corpo JSON do próprio backend, o mesmo do 403 de ``sessionId`` ausente (ver ``verificar_resposta``).
_ENVELOPE_DE_ERRO = {"userMessage": "Tentativa inválida de acesso ao sistema"}
