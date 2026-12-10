"""As linhas de :meth:`~.client.DatajudScraper.contar_processos`: a contagem de cada alias, ou a falha dela."""
from __future__ import annotations

import logging
from typing import Any

from .paginacao import _descrever_resposta_parcial
from .parse import contagem_da_resposta

logger = logging.getLogger(__name__)


def linha_de_falha(tribunal: str, alias: str, motivo: str, causa: object) -> dict[str, Any]:
    """A linha do tribunal cuja contagem falhou, com ``motivo`` em ``error``; ``causa`` vai para o log."""
    logger.warning("DataJud: contagem do alias %s falhou: %s", alias, causa)
    return {"tribunal": tribunal, "alias": alias, "count": None, "relation": None, "error": motivo}


def linha_da_contagem(tribunal_sigla: str, alias: str, api_response: dict[str, Any]) -> dict[str, Any]:
    """A linha do alias que respondeu: a contagem, ou a falha dela (resposta parcial, forma errada)."""
    # Antes do formato: resposta parcial é a causa, mesmo se ``hits.total`` vier faltando.
    parcial = _descrever_resposta_parcial(api_response, "a contagem pode estar incompleta")
    if parcial:  # Contagem menor que a real, como a página parcial de ``listar_processos``
        return linha_de_falha(tribunal_sigla, alias, f"RuntimeError: {parcial}", parcial)
    try:
        count, relation = contagem_da_resposta(api_response)
    except TypeError as exc:  # JSON na forma errada: ``json_invalido``, como no JusBR e na PDPJ
        return linha_de_falha(tribunal_sigla, alias, "json_invalido", exc)
    return {"tribunal": tribunal_sigla, "alias": alias, "count": count, "relation": relation, "error": None}
