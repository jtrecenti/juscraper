"""Busca de processos ("feitos") da Consulta Judicial Unificada da Justiça Militar da União.

A aba "Processos" do portal (``consulta.php?search_filter_option=feitos``)
lista os processos do STM e das Auditorias das Circunscrições Judiciárias
Militares, com a capa, os assuntos, as partes, os representantes e, nos
processos em papel, os feitos relacionados. Ela divide com a jurisprudência
o endereço, o contador de documentos, o aviso de busca vazia e o WAF.

Medido em 05/12/2026 contra o portal inteiro (159.701 processos): a página
traz no máximo 200 processos, mesmo pedindo mais; a ordem é estável entre
pedidos (a mesma página pedida duas vezes traz os mesmos processos, na mesma
ordem); e a paginação vai até o fim sem filtro (``start=150000`` trouxe 200
processos). O mesmo número de processo aparece em classes e órgãos
diferentes: a chave de um processo é número, classe e órgão.
"""
from __future__ import annotations

import functools
from typing import Any

from juscraper.common.opcoes import CatalogosLidos
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    Contagem,
    Paginas,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .download import Aba, baixar_pagina, conferir_filtros, total_de_documentos, valor_do_filtro
from .listar_processos_parse import chave, paineis, processos_parse_manager

# O portal corta em 200 processos por página, mesmo pedindo mais.
PROCESSOS_POR_PAGINA = 200

# Filtro do método público -> parâmetro da coluna "Filtrar por" da aba de processos.
FILTROS = {
    "meio": "fq_meio",
    "cjm": "fq_cjm",
    "orgao": "fq_orgao",
    "conselho": "fq_conselho",
    "classe": "fq_classe",
    "assunto": "fq_assunto_pesquisa",
    "situacao": "fq_situacao",
}


def build_processos_params(pesquisa: str, pagina: int = 1, **filtros: str | None) -> dict[str, str]:
    """Monta a query string da busca de processos do STM.

    Repete o que o portal envia na busca por número: ``pesquisa`` (o número,
    completo ou parcial) vai em ``search_input``, ``q`` e ``q_or``. Sem
    ``pesquisa``, ``q`` vai como ``*``, que lista o que os filtros selecionam
    (ou o portal inteiro, sem filtro). ``filtros`` aceita as chaves de
    :data:`FILTROS`; ``None`` ou vazio não entra na query.
    """
    params = {
        "search_filter_option": "feitos",
        "search_filter": "numero",
        "search_input": pesquisa,
        "q": pesquisa or "*",
        "q_or": pesquisa,
        "start": str((pagina - 1) * PROCESSOS_POR_PAGINA),
        "rows": str(PROCESSOS_POR_PAGINA),
    }
    for nome, valor in filtros.items():
        if valor and valor.strip():
            params[FILTROS[nome]] = valor_do_filtro(valor)
    return params


def processos_da_pagina(html: str) -> tuple[int, list[str]] | None:
    """Processos de uma página e a chave de cada um; ``None`` sem o contador nem o aviso de busca vazia."""
    if total_de_documentos(html) is None:
        return None
    lidos = paineis(html)
    return len(lidos), [chave(painel) for painel in lidos]


def processos_contagem(html: str) -> Contagem:
    """Lê os totais de processos e de páginas de uma página da busca de processos.

    Raises:
        ValueError: Quando a página não traz o contador nem o aviso de busca vazia.
    """
    return contagem_pelos_resultados(
        total_de_documentos(html), resultados_por_pagina=PROCESSOS_POR_PAGINA, tribunal="STM"
    )


def processos_download_manager(
    pesquisa: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    **filtros: Any,
) -> list[str]:
    """Baixa as páginas de resultados da busca de processos do STM.

    ``filtros`` leva os filtros de :data:`FILTROS` (``None`` não entra na busca),
    conferidos antes da busca no menu do portal, salvo ``meio``, de dois valores,
    que o schema já conferiu; e, em ``catalogos``, os menus já lidos pela
    instância do raspador.
    Cada página passa pela conferência do laço comum: a que não traz o
    contador nem o aviso de busca vazia, a que vem sem processo dentro do
    total, a primeira de várias que não vem cheia (200 processos) e a que
    repete processos de outra (pela chave número, classe e órgão) levantam.

    Raises:
        ValueError: Quando um filtro não está no menu do portal.
        BotChallengeBlockedError: Quando o WAF recusa a requisição.
        PaginaInesperadaError: Quando uma página reprova na conferência.
            Herda de ``ValueError``.

    Returns:
        O HTML de cada página, na ordem pedida; vazio com ``retomada``, cujas
            tabelas ficam na pasta.
    """
    # O menu é lido no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    catalogos: CatalogosLidos | None = filtros.pop("catalogos", None)
    request_fn = IntervaloEntrePedidos().em_cada(sleep_time, request_fn)  # a lista de opções também espera
    aba = Aba("processos", build_processos_params(""), {f: campo for f, campo in FILTROS.items() if f != "meio"})
    conferido = functools.cache(lambda: filtros | conferir_filtros(filtros, aba, request_fn, catalogos))
    return baixar_paginas_pedidas(
        paginas,
        lambda pagina: baixar_pagina(request_fn, build_processos_params(pesquisa, pagina, **conferido()), "processos"),
        processos_contagem,
        OpcoesDoLaco(
            tribunal="STM",
            ler_parcial=processos_parse_manager,
            sleep_time=sleep_time,
            itens_da_pagina=processos_da_pagina,
            itens="processos",
            retomada=retomada,
        ),
    )
