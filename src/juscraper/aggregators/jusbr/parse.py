"""Parse das respostas da API do JusBR, cuja forma os ``fetch_*`` de :mod:`.download` já conferiram."""

import logging
from typing import Any

logger = logging.getLogger(__name__)


def parse_process_list_response(json_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Devolve os processos da chave ``content`` da listagem."""
    processos: list[dict[str, Any]] = json_data["content"]
    return processos


def parse_process_details_response(
    json_data: dict[str, Any] | list[dict[str, Any]],
    cnj_searched: str,
) -> dict[str, Any]:
    """Monta a linha de :meth:`JusbrScraper.cpopg`; de uma lista de detalhes, usa só o primeiro, com aviso."""
    if isinstance(json_data, dict):
        detalhes = json_data
    else:
        detalhes = json_data[0]
        if len(json_data) > 1:
            logger.warning(
                "A API de detalhes devolveu uma lista com %d itens para o CNJ %s; só o primeiro é usado.",
                len(json_data), cnj_searched,
            )
    return {
        'processo': cnj_searched,
        'numeroProcesso': detalhes.get('numeroProcesso'),
        'idCodexTribunal': detalhes.get('idCodexTribunal'),
        'detalhes': detalhes,
    }
