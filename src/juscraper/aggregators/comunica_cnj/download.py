"""Pedido da API de Comunicações Processuais do CNJ: GET paginado (1-based) que devolve ``count`` e ``items``."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ...common.cnj import clean_cnj
from ...common.opcoes import Opcoes
from ...utils.catalogo import opcoes_do_portal

if TYPE_CHECKING:
    from .schemas import InputListarComunicacoesComunicaCNJ

logger = logging.getLogger(__name__)

BASE_URL = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"

#: As instituições que mandam comunicações, por estado: a lista da caixa "Tribunal" do site. Medido em 26/12/2026:
#: tem 93 siglas, e as 57 que apareceram em 1.000 comunicações estão nela. A API responde zero, sem erro, à sigla em
#: outra caixa ("tjsp") e HTTP 500 ("O sistema está muito ocupado") à que não está na lista, como "STF" e "TRE-PB".
TRIBUNAIS_URL = f"{BASE_URL}/tribunal"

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


def ler_siglas(estados: list[dict[str, Any]]) -> dict[str, Opcoes[str]]:
    """As siglas da resposta de :data:`TRIBUNAIS_URL`, sem repetir as das instituições que servem a vários estados."""
    siglas = [str(inst.get("sigla") or "") for estado in estados for inst in estado.get("instituicoes") or []]
    opcoes = opcoes_do_portal(siglas, rotulo="ComunicaCNJ", filtro="sigla_tribunal", onde="na lista do site")
    return {"sigla_tribunal": opcoes}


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
