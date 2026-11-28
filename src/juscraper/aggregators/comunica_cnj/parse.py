"""Parsing de respostas do endpoint ComunicaCNJ.

A API atual devolve ``items`` (em ingles) — versoes anteriores usavam
``itens`` (em portugues). Este parser aceita ambos para compatibilidade,
priorizando ``items``.
"""
from __future__ import annotations

import logging
from typing import Any

import requests

from ...core.parse_utils import normalizar_texto
from ...utils.pagination import contagem_json

logger = logging.getLogger(__name__)


def _itens(dados: object) -> list[Any] | None:
    """``items`` (ou o ``itens`` antigo) da resposta decodificada; ``None`` fora da forma esperada."""
    if not isinstance(dados, dict):
        return None
    items = dados.get("items")
    if items is None:
        items = dados.get("itens")
    return items if isinstance(items, list) else None


def _corpo_json(response: requests.Response) -> object:
    try:
        return response.json()
    except ValueError:  # corpo que não é JSON (página de manutenção, HTML do proxy)
        return None


def eh_lista_de_comunicacoes(response: requests.Response) -> bool:
    """Diz se a resposta é a página de comunicações: objeto JSON com a lista ``items``.

    A resposta de erro da API (``{"status": "error", "message": ...}``) e o
    corpo que não é JSON não trazem a lista; lidos sem a conferência, viravam
    página vazia.
    """
    return _itens(_corpo_json(response)) is not None


def contar_itens(response: requests.Response) -> int | None:
    """Comunicações da página; ``None`` quando a resposta não traz a lista ``items``."""
    items = _itens(_corpo_json(response))
    return None if items is None else len(items)


def ids_das_comunicacoes(response: requests.Response) -> list[Any]:
    """``id`` de cada comunicação da página, para conferir que ela não repete outra."""
    return [item["id"] for item in _itens(_corpo_json(response)) or [] if isinstance(item, dict) and "id" in item]


def parse_count(response: requests.Response) -> int | None:
    """Le o total de resultados (``count``) a partir da resposta JSON.

    Devolve ``None`` quando ``count`` falta ou nao e inteiro >= 0
    (:func:`~juscraper.utils.pagination.contagem_json`): o client o passa a
    :func:`~juscraper.utils.pagination.resolve_total_pages`, que levanta
    ``PaginaInesperadaError`` em vez de estimar o total.
    """
    return contagem_json(_corpo_json(response), "count")


def parse_items(response: requests.Response) -> list[dict[str, Any]]:
    """Extrai a lista de comunicacoes da resposta.

    A chave canonica e ``items`` (a API mudou de ``itens`` para ``items``
    em algum momento de 2025-2026). Mantemos fallback para ``itens`` por
    seguranca.
    """
    items = _itens(response.json()) or []
    for item in items:
        if "texto" in item:
            item["texto"] = normalizar_texto(item["texto"])
    return list(items)
