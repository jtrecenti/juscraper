"""Leitura das respostas do ComunicaCNJ."""
from __future__ import annotations

from typing import Any

from ...common.texto import normalizar_texto
from ...core.corpo_json import RespostaComJson, corpo_json
from ...utils.pagination import RespostaJson

#: Onde a resposta decodificada por :func:`ler_resposta` traz a contagem, as comunicações e o ``id`` de cada uma.
RESPOSTA = RespostaJson(("count",), ("items",), "id")


def ler_resposta(response: RespostaComJson) -> object:
    """Decodifica o corpo JSON, com o ``itens`` antigo lido como ``items``; ``None`` se o corpo não é JSON."""
    dados = corpo_json(response)
    if isinstance(dados, dict) and dados.get("items") is None and "itens" in dados:
        return {**dados, "items": dados["itens"]}
    return dados


def parse_items(dados: object) -> list[dict[str, Any]]:
    """As comunicações da resposta, com o ``texto`` normalizado em cópias: ``dados`` não muda."""
    return [
        {**item, "texto": normalizar_texto(item["texto"])} if "texto" in item else item
        for item in RESPOSTA.lista(dados) or []
    ]
