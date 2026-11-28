"""Parsing de respostas do endpoint ComunicaCNJ.

A API atual devolve ``items`` (em ingles) — versoes anteriores usavam
``itens`` (em portugues). :func:`ler_resposta` aceita ambos, priorizando
``items``, e as demais funcoes leem a resposta ja decodificada.
"""
from __future__ import annotations

from typing import Any

import requests

from ...core.parse_utils import corpo_json, normalizar_texto
from ...utils.pagination import itens_json


def ler_resposta(response: requests.Response) -> object:
    """Decodifica o corpo JSON uma vez só, com o ``itens`` antigo lido como ``items``.

    Devolve ``None`` quando o corpo não é JSON (página de manutenção, HTML do
    proxy): a conferência do tipo da página o recusa como recusa a resposta de
    erro da API (``{"status": "error", "message": ...}``), que não traz a lista.
    """
    dados = corpo_json(response)
    if isinstance(dados, dict) and dados.get("items") is None and "itens" in dados:
        return {**dados, "items": dados["itens"]}
    return dados


def parse_items(dados: object) -> list[dict[str, Any]]:
    """Extrai a lista de comunicações da resposta decodificada por :func:`ler_resposta`.

    Normaliza o ``texto`` de cada comunicação em cópias, sem alterar ``dados``,
    que a coleta parcial pode ler de novo; sem a lista ``items``, devolve lista
    vazia.
    """
    return [
        {**item, "texto": normalizar_texto(item["texto"])} if "texto" in item else item
        for item in itens_json(dados, "items") or []
    ]
