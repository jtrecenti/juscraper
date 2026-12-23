"""Helpers dos contratos do ``cjsg`` do TJPE (+Jurisprudência, API JSON).

Os samples de busca guardam a resposta como ``{"cabecalhos": {"X-Total-Count":
...}, "corpo": [...]}`` (``tests/fixtures/capture/tjpe.py``): a contagem vem no
cabeçalho, e o corpo é a lista de decisões.
"""
from __future__ import annotations

import json
from functools import cache
from typing import Any

import responses

from juscraper.courts.tjpe.download import ASSUNTOS_URL, CLASSES_URL, RELATORES_URL, SEARCH_URL
from tests._helpers import load_sample, params_enviados

# A janela de data dos samples de "dano moral" ``results_normal_page_01`` e ``_02``.
JANELA = {"data_julgamento_inicio": "01/03/2016", "data_julgamento_fim": "10/03/2016"}

_ARQUIVO_DO_CATALOGO = {RELATORES_URL: "relatores.json", CLASSES_URL: "classes.json", ASSUNTOS_URL: "assuntos.json"}


def sample(nome: str) -> dict[str, Any]:
    """O sample de busca ``tests/tjpe/samples/cjsg/<nome>.json``."""
    dados: dict[str, Any] = json.loads(load_sample("tjpe", f"cjsg/{nome}.json"))
    return dados


def registrar_busca(dados: dict[str, Any], *, params: dict[str, str] | None = None) -> None:
    """Registra no ``responses`` a resposta da busca, com o cabeçalho e o corpo do sample.

    Com ``params``, só casa o ``GET`` com exatamente essa query string.
    """
    match = [responses.matchers.query_param_matcher(params)] if params is not None else []
    responses.add(
        responses.GET, SEARCH_URL, json=dados["corpo"], headers=dados["cabecalhos"], status=200, match=match
    )


def registrar_catalogo(url: str) -> None:
    """Registra a lista do formulário em ``url`` com o sample capturado."""
    corpo = json.loads(load_sample("tjpe", f"cjsg/{_ARQUIVO_DO_CATALOGO[url]}"))
    responses.add(responses.GET, url, json=corpo, status=200)


@cache
def _decisoes_lidas() -> tuple[dict[str, Any], ...]:
    return (*sample("results_normal_page_01")["corpo"], *sample("results_normal_page_02")["corpo"])


def decisoes() -> list[dict[str, Any]]:
    """As 130 decisões dos samples de "dano moral" na :data:`JANELA`, da mais recente à mais antiga.

    Lidas uma vez: a API simulada chama esta função a cada pedido, e ninguém muda as decisões.
    """
    return list(_decisoes_lidas())


def api_por_data(request, defeituosas=frozenset(), n_decisoes=130):
    """A API sobre as ``n_decisoes`` primeiras dos samples: filtra pela data, pagina e conta.

    A busca sem data conta 10.000, o teto, como "dano moral" sem data. A
    página que contém uma das ``defeituosas`` (pela ``chave``) responde
    HTTP 500, como a decisão que a API não serve (19/12/2026).
    """
    itens = decisoes()[:n_decisoes]
    query = params_enviados(request)
    inicio = query.get("dataJulgamento.greaterThanOrEqual")
    fim = query.get("dataJulgamento.lessThanOrEqual")
    if inicio is None and fim is None:
        contagem = 10_000
    else:
        itens = [i for i in itens if (inicio or "0000") <= i["dataJulgamentoString"][:10] <= (fim or "9999")]
        contagem = len(itens)
    pagina, tamanho = int(str(query["page"])), int(str(query["size"]))
    corpo = itens[pagina * tamanho:(pagina + 1) * tamanho]
    if any(item["chave"] in defeituosas for item in corpo):
        return 500, {}, "Erro ao processar a consulta."
    return 200, {"X-Total-Count": str(contagem)}, json.dumps(corpo)
