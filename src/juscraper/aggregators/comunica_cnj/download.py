"""Funcoes de download para o agregador ComunicaCNJ.

A API publica de Comunicacoes Processuais do CNJ
(``https://comunicaapi.pje.jus.br/api/v1/comunicacao``) e um endpoint REST
GET com paginacao 1-based. Cada chamada devolve um JSON com:

- ``count`` (int): total de comunicacoes que casam com o filtro.
- ``items`` (list[dict]): pagina atual.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ...utils.cnj import clean_cnj

if TYPE_CHECKING:
    from .schemas import InputListarComunicacoesComunicaCNJ

logger = logging.getLogger(__name__)

BASE_URL = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"

DEFAULT_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Encoding": "gzip, deflate, br",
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
    """Monta a querystring aceita pelo endpoint de listagem.

    Args:
        inp: Filtros validados da busca. ``pesquisa`` vai no parametro
            ``texto`` (``""`` o omite); ``numero_processo``, em
            ``numeroProcesso``, so com os digitos; ``itens_por_pagina``, em
            ``itensPorPagina``; ``data_disponibilizacao_inicio``/``_fim``
            (ISO ``YYYY-MM-DD``), em ``dataDisponibilizacaoInicio``/``Fim``.
            Filtro ``None`` omite o parametro.
        pagina: Numero da pagina (1-based).
    """
    params: dict[str, Any] = {
        "itensPorPagina": inp.itens_por_pagina,
        "pagina": pagina,
    }
    if inp.pesquisa:
        params["texto"] = inp.pesquisa
    if inp.numero_processo is not None:
        params["numeroProcesso"] = clean_cnj(inp.numero_processo)
    if inp.data_disponibilizacao_inicio is not None:
        params["dataDisponibilizacaoInicio"] = inp.data_disponibilizacao_inicio
    if inp.data_disponibilizacao_fim is not None:
        params["dataDisponibilizacaoFim"] = inp.data_disponibilizacao_fim
    return params
