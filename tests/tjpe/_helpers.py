"""Helpers dos contratos do ``cjsg`` do TJPE (+Jurisprudência, API JSON).

Os samples de busca guardam a resposta como ``{"cabecalhos": {"X-Total-Count":
...}, "corpo": [...]}`` (``tests/fixtures/capture/tjpe.py``): a contagem vem no
cabeçalho, e o corpo é a lista de decisões.
"""
from __future__ import annotations

import json
from typing import Any

import responses

from juscraper.courts.tjpe.download import ASSUNTOS_URL, CLASSES_URL, RELATORES_URL, SEARCH_URL
from tests._helpers import load_sample

CATALOGOS = {"relator": RELATORES_URL, "classe": CLASSES_URL, "assunto": ASSUNTOS_URL}
_ARQUIVO_DO_CATALOGO = {RELATORES_URL: "relatores.json", CLASSES_URL: "classes.json", ASSUNTOS_URL: "assuntos.json"}


def sample(nome: str) -> dict[str, Any]:
    """O sample de busca ``tests/tjpe/samples/cjsg/<nome>.json``."""
    dados: dict[str, Any] = json.loads(load_sample("tjpe", f"cjsg/{nome}.json"))
    return dados


def total(dados: dict[str, Any], novo: int | None) -> dict[str, Any]:
    """O sample com o ``X-Total-Count`` trocado por ``novo``, ou sem ele com ``None``."""
    cabecalhos = {k: v for k, v in dados["cabecalhos"].items() if k != "X-Total-Count"}
    if novo is not None:
        cabecalhos["X-Total-Count"] = str(novo)
    return {**dados, "cabecalhos": cabecalhos}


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


def chamadas_da_busca() -> list[Any]:
    """Os ``GET`` de busca já feitos, sem os das listas do formulário."""
    return [chamada for chamada in responses.calls if (chamada.request.url or "").split("?")[0] == SEARCH_URL]
