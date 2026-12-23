"""Leitura das respostas do ComunicaCNJ."""
from __future__ import annotations

from typing import Any

from ...common.cnj import format_cnj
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
    """As comunicações da resposta, lidas por :func:`_comunicacao` em cópias: ``dados`` não muda."""
    return [_comunicacao(item) for item in RESPOSTA.lista(dados) or []]


def _comunicacao(item: dict[str, Any]) -> dict[str, Any]:
    """O item com o ``texto`` normalizado e o ``numero_processo`` da API em ``processo``, no formato CNJ.

    A API manda só os 20 dígitos; o número que não tem 20 dígitos sai como veio.
    """
    linha = {"processo" if chave == "numero_processo" else chave: valor for chave, valor in item.items()}
    if "processo" in linha:
        linha["processo"] = format_cnj(linha["processo"], strict=False)
    if "texto" in linha:
        linha["texto"] = normalizar_texto(linha["texto"])
    return linha
