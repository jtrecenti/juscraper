"""Pedidos à busca de atos do CNJ (``atos.cnj.jus.br``): o formulário, as páginas e o ato."""
from __future__ import annotations

import functools
import re
from collections.abc import Hashable, Mapping
from typing import TYPE_CHECKING

from ...common.opcoes import CatalogosLidos, Opcao, Opcoes
from ...core.exceptions import PaginaInesperadaError
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...utils.catalogo import conferir_nomes, ler_lista
from ...utils.pagination import (
    Contagem,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    menor_pagina,
    parse_page_number,
)
from ...utils.pagination.laco import OpcoesDoLaco
from .atos_parse import ATOS_URL, ler_linhas, tabela_de_atos

if TYPE_CHECKING:
    from ...core.http import RequestFn
    from .schemas import InputListarAtosCNJ

#: O portal ignora ``per_page`` (28/12/2026).
ATOS_POR_PAGINA = 10
_FILTROS_DE_UM_NOME = ("situacao", "origem", "tema")
_PAGINA_DO_LINK = re.compile(r"[?&]page=(\d+)")


def params_da_busca(inp: InputListarAtosCNJ, codigos: Mapping[str, list[str]], pagina: int) -> list[tuple[str, str]]:
    """Os campos do formulário, com o código dos filtros pelo nome.

    Todos vão, também os vazios: sem algum deles, o portal responde com a lista vazia, sem erro (28/12/2026).
    """
    return [
        ("atos", "sim"),
        *(("tipoAto[]", codigo) for codigo in codigos.get("tipo", [])),
        ("numero", str(inp.numero or "")),
        ("ano", str(inp.ano or "")),
        ("argumento", inp.pesquisa),
        *((filtro, "".join(codigos.get(filtro, []))) for filtro in ("origem", "situacao", "tema")),
        ("page", str(pagina)),
    ]


def ler_opcoes(pagina: str) -> dict[str, Opcoes[str]]:
    """As opções dos filtros pelo nome, com o código de cada uma, do formulário da busca."""
    doc = parse_html(pagina)
    opcoes = {
        # O rótulo é o que segue a caixa: o ``for`` do de "Recomendação Conjunta" aponta para a de "Resolução".
        "tipo": [
            Opcao(element_text(caixa.getnext(), strip=True), caixa.get("value") or "")
            for caixa in css_select(doc, 'input[name="tipoAto[]"]')
        ]
    }
    for filtro in _FILTROS_DE_UM_NOME:
        opcoes[filtro] = [
            Opcao(element_text(opcao, strip=True), codigo)
            for opcao in css_select(doc, f'select[name="{filtro}"] option') if (codigo := opcao.get("value"))
        ]
    return {
        filtro: Opcoes(lista, rotulo="CNJ atos", filtro=filtro, onde="na lista do formulário")
        for filtro, lista in opcoes.items()
    }


def _codigos(inp: InputListarAtosCNJ, request_fn: RequestFn, catalogos: CatalogosLidos) -> dict[str, list[str]]:
    """O código de cada filtro pelo nome, lido no formulário só quando algum veio."""
    def opcoes_de(filtro: str) -> Opcoes[str]:
        return ler_lista(
            catalogos, "formulário", filtro, lambda: ler_opcoes(request_fn("GET", ATOS_URL, perfil="listagem").text)
        )

    de_um_nome = {filtro: getattr(inp, filtro) for filtro in _FILTROS_DE_UM_NOME}
    return {
        **conferir_nomes({"tipo": inp.tipo}, opcoes_de, varios=True).nomes,
        **conferir_nomes(de_um_nome, opcoes_de, varios=False).nomes,
    }


def _ids_da_pagina(pagina: str) -> tuple[int, list[Hashable]] | None:
    linhas = ler_linhas(parse_html(pagina))
    return None if linhas is None else (len(linhas), [linha["id_ato"] for linha in linhas])


def _ultima_do_paginador(doc: HtmlElement) -> int | None:
    """A última página que o paginador mostra; ``None`` sem paginador, na busca de uma página só."""
    achadas = [_PAGINA_DO_LINK.search(link.get("href") or "") for link in css_select(doc, "ul.pagination a[href]")]
    atual = [element_text(item, strip=True) for item in css_select(doc, "ul.pagination li.active")]
    textos = [*(achada.group(1) for achada in achadas if achada), *atual]
    return max((parse_page_number(t, tribunal="CNJ", origem="paginador dos atos") for t in textos), default=None)


def contagem(pagina: str) -> Contagem:
    """O total de páginas, do paginador, que não diz o de atos; na página única, os atos dela.

    Raises:
        PaginaInesperadaError: A página não traz a lista, ou a traz vazia sem ser a da busca sem resultado.
    """
    doc = parse_html(pagina)
    linhas = ler_linhas(doc)
    # O bloco do paginador vem também na página única, sem nada dentro, e só falta na busca sem resultado.
    if linhas is None or bool(linhas) != (css_first(doc, "div.row > div.col-md-auto") is not None):
        raise PaginaInesperadaError(
            "CNJ atos: a resposta não é a lista de atos, nem a da busca sem resultado.",
            tribunal="CNJ", etapa="contagem", url=ATOS_URL,
        )
    if (ultima := _ultima_do_paginador(doc)) is None:
        return contagem_pelos_resultados(len(linhas), resultados_por_pagina=ATOS_POR_PAGINA, tribunal="CNJ")
    return Contagem(n_pags=ultima, n_resultados=None, resultados_por_pagina=ATOS_POR_PAGINA)


def baixar_atos(
    inp: InputListarAtosCNJ,
    *,
    request_fn: RequestFn,
    catalogos: CatalogosLidos,
    retomada: Retomada | None,
) -> list[str]:
    """As páginas pedidas da busca; com ``retomada``, elas ficam na pasta e a lista volta vazia.

    Raises:
        ValueError: Nome que não está na lista do formulário, antes da busca.
        PaginaInesperadaError: Resposta que não é a lista de atos, ou página vazia ou repetida dentro do total.
    """
    # Lidos no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    codigos = functools.cache(lambda: _codigos(inp, request_fn, catalogos))

    def buscar(pagina: int) -> str:
        return request_fn("GET", ATOS_URL, params=params_da_busca(inp, codigos(), pagina), perfil="listagem").text

    primeira = menor_pagina(inp.paginas_normalizadas)

    def contagem_da_busca(pagina: str) -> Contagem:
        lida = contagem(pagina)
        # A página além da última vem como a da busca sem resultado; o total sai da página 1.
        return contagem(buscar(1)) if primeira > 1 and lida.n_resultados == 0 else lida

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        buscar,
        contagem_da_busca,
        OpcoesDoLaco(
            tribunal="CNJ",
            ler_parcial=tabela_de_atos,
            sleep_time=0,  # a pausa é a de ``request_fn``
            itens_da_pagina=_ids_da_pagina,
            itens="atos",
            retomada=retomada,
        ),
    )
