"""Pedido da API de Comunicações Processuais do CNJ: GET paginado (1-based) que devolve ``count`` e ``items``."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ...common.cnj import clean_cnj

if TYPE_CHECKING:
    from .schemas import InputListarComunicacoesComunicaCNJ

logger = logging.getLogger(__name__)

BASE_URL = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"

DEFAULT_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,en-US;q=0.7,en;q=0.3",
    "Connection": "keep-alive",
    "Origin": "https://comunica.pje.jus.br",
    "Referer": "https://comunica.pje.jus.br/",
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64; rv:139.0) "
        "Gecko/20100101 Firefox/139.0"
    ),
}


def build_listar_comunicacoes_params(inp: InputListarComunicacoesComunicaCNJ, pagina: int) -> dict[str, Any]:
    """Querystring da página ``pagina`` (1-based) da busca de ``inp``; filtro vazio fica de fora."""
    params: dict[str, Any] = {
        "itensPorPagina": inp.itens_por_pagina,
        "pagina": pagina,
    }
    if inp.pesquisa:
        params["texto"] = inp.pesquisa
    if inp.numero_processo is not None:
        params["numeroProcesso"] = clean_cnj(inp.numero_processo)
    if inp.sigla_tribunal is not None:
        params["siglaTribunal"] = inp.sigla_tribunal
    if inp.data_disponibilizacao_inicio is not None:
        params["dataDisponibilizacaoInicio"] = inp.data_disponibilizacao_inicio
    if inp.data_disponibilizacao_fim is not None:
        params["dataDisponibilizacaoFim"] = inp.data_disponibilizacao_fim
    return params
