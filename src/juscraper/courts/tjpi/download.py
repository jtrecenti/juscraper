"""Baixa o HTML da pesquisa de jurisprudência do TJPI."""
import functools
import re
from urllib.parse import parse_qs, urlparse

from juscraper.common.opcoes import CatalogosLidos, Opcoes
from juscraper.core.html import HtmlElement, css_select, element_text, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.catalogo import conferir_nomes, ler_lista, opcoes_do_portal
from juscraper.utils.pagination import (
    AvisoVazio,
    Contagem,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    extract_count_with_cascade,
    menor_pagina,
    parse_page_number,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPI

PORTAL = "https://jurisprudencia.tjpi.jus.br"
BASE_URL = f"{PORTAL}/jurisprudences/search"
RESULTS_PER_PAGE = 25
#: Os filtros pelo nome, com o mesmo nome no ``select`` do formulário.
FILTROS_PELO_NOME = ("relator", "classe", "orgao")
#: O termo da busca que só serve para ler o formulário: a página inicial não o traz, e a de uma busca sem resultado
#: é a menor que o traz (26 KB).
TERMO_DO_CATALOGO = "juscraper_lista_de_opcoes"


def _ler_catalogo(request_fn: RequestFn) -> dict[str, Opcoes[str]]:
    """As listas de opções do formulário, que vêm em toda página de busca.

    Medido em 26/12/2026: as listas seguem o índice. As três classes que saíram delas desde a captura anterior dão
    zero, e todo relator, classe e órgão dos samples está nelas.
    """
    resp = request_fn("GET", BASE_URL, params={"q": TERMO_DO_CATALOGO}, perfil="cjsg")
    resp.encoding = "utf-8"
    doc = parse_html(resp.text)
    return {
        filtro: opcoes_do_portal(
            [opcao.get("value") or "" for opcao in css_select(doc, f'select[name="{filtro}"] option')],
            rotulo="TJPI cjsg",
            filtro=filtro,
            onde="na lista do formulário",
        )
        for filtro in FILTROS_PELO_NOME
    }


def build_cjsg_params(inp: InputCJSGTJPI, page: int = 1) -> dict:
    """Monta a query string da busca do TJPI.

    As datas de publicação vão em ``data_min``/``data_max``, o campo que o
    formulário chama só de "Data" (#1454), em ``AAAA-MM-DD``, o
    ``BACKEND_DATE_FORMAT`` de ``InputCJSGTJPI``: seguem como
    ``apply_input_pipeline_search`` as deixou.

    Args:
        inp: Filtros validados da busca; os vazios ficam fora da query.
        page: Página pedida, a partir de 1.

    Returns:
        Os parâmetros do ``GET`` de :data:`BASE_URL`.
    """
    params = {"q": inp.pesquisa, "page": str(page)}
    if inp.tipo:
        params["tipo"] = inp.tipo
    if inp.relator:
        params["relator"] = inp.relator
    if inp.classe:
        params["classe"] = inp.classe
    if inp.orgao:
        params["orgao"] = inp.orgao
    if inp.data_publicacao_inicio:
        params["data_min"] = inp.data_publicacao_inicio
    if inp.data_publicacao_fim:
        params["data_max"] = inp.data_publicacao_fim
    return params


_LAST_PAGE_TEXT = "\u00bb"  # », rótulo do link de última página
# Cascata da contagem. O rótulo fica num ``<div class="pb-3">`` sem outra
# classe; o seletor exige a classe exata porque ``div.pb-3`` casaria também o
# contêiner da página (``content pt-3 pb-3 d-flex``), que guarda as ementas.
# O HTML da página só entra (``fallback_html``) quando o seletor não casa
# nenhum elemento com texto, e por isso as duas regex começam em "Exibindo" e
# exigem "jurisprudência(s)" depois do número: "de um total de 84 prestações"
# numa ementa não casa. Se o seletor casar um div cujo texto as regex não
# reconhecem, a contagem vem ``None`` e, sem o aviso de busca vazia,
# ``resolve_total_pages`` levanta.
_COUNT_SELECTORS = ('div[class="pb-3"]',)
# O número vem em ``<b>``; ``_SEP`` aceita espaço e tag entre as palavras para
# que a mesma regex sirva ao texto do rótulo e ao HTML do fallback.
_SEP = r"(?:\s|&nbsp;|<[^>]+>)*"
_COUNT_PATTERNS = (
    # Várias páginas: "Exibindo 1 - 25 de um total de <b>137865</b> jurisprudência(s)".
    re.compile(
        rf"Exibindo{_SEP}[\d.]+{_SEP}-{_SEP}[\d.]+{_SEP}de um total de{_SEP}([\d.]+){_SEP}jurisprud",
        re.IGNORECASE,
    ),
    # Página única: "Exibindo <b>5</b> jurisprudência(s)".
    re.compile(rf"Exibindo{_SEP}([\d.]+){_SEP}jurisprud", re.IGNORECASE),
)
# Busca sem resultados: "Sem resultados para:" e o termo pesquisado num
# ``div.col-md-6`` dentro de ``div.p-4``, contêiner que a página de resultados
# não tem (lá é ``div.p-md-4``). O marcador só vale nesse contêiner: "sem
# resultados para a localização de bens" numa ementa não zera a contagem.
_AVISO_VAZIO = AvisoVazio(("div.p-4 div.col-md-6",), ("Sem resultados para:",))


# Cada jurisprudência é um ``div[data-controller="clipboard reveal"]`` com o
# link ``/jurisprudences/<id>/public``.
_ITEM = 'data-controller="clipboard reveal"'
_ITEM_ID = re.compile(r'href="/jurisprudences/(\d+)/public"')


def _jurisprudencias(html: str) -> tuple[int, list[str]] | None:
    """Jurisprudências da página e os ids delas; ``None`` quando ela não traz a contagem nem o aviso de busca vazia.

    As regex da contagem rodam no HTML bruto, como no ``fallback_html`` de
    :func:`_contagem`, sem parsear a página de novo. Só a página sem a
    contagem é parseada, para procurar o aviso de busca vazia no contêiner dele.
    """
    if any(regex.search(html) for regex in _COUNT_PATTERNS):
        n_itens = html.count(_ITEM)
    elif _AVISO_VAZIO.presente(html):
        n_itens = 0
    else:
        return None
    return n_itens, _ITEM_ID.findall(html)


def _last_page_links(doc: HtmlElement) -> set[int]:
    """Lê os totais dos links ``»`` da página inteira.

    O link de última página não tem classe, ``rel`` nem ``aria-label``
    próprios: é um ``a.page-link`` como os numerados, e só o rótulo ``»``
    o distingue. A busca cobre a página inteira, e não só ``ul.pagination``,
    para que uma troca de tema do paginador não esconda o link da conferência.
    """
    totais = set()
    for link in css_select(doc, "a[href]"):
        if element_text(link, strip=True) != _LAST_PAGE_TEXT:
            continue
        href = link.attrib["href"]
        pagina = parse_qs(urlparse(href).query).get("page", [""])[0]
        totais.add(parse_page_number(pagina, tribunal="TJPI", origem=f"link » {href!r}"))
    return totais


def _contagem(html: str) -> Contagem:
    """Extrai os totais de jurisprudências e de páginas de uma página de resultados, num parse só.

    O total sai da contagem "de um total de N jurisprudência(s)" dividida por
    ``RESULTS_PER_PAGE``, e os links ``»`` da página são conferidos contra ele
    por :func:`~juscraper.utils.pagination.resolve_total_pages`. Toda página de
    resultados traz a contagem, e a busca vazia traz o aviso, que conta ``0``;
    ``cjsg_download_manager`` a lê na menor página pedida e, se ela vier com o
    aviso, na página 1.

    Raises:
        ValueError: Nos casos de :func:`~juscraper.utils.pagination.resolve_total_pages`
            e de :func:`~juscraper.utils.pagination.parse_page_number`.
    """
    doc = parse_html(html)
    n_jurisprudencias = extract_count_with_cascade(
        doc,
        css_selectors=_COUNT_SELECTORS,
        regex_patterns=_COUNT_PATTERNS,
        aviso_vazio=_AVISO_VAZIO,
        fallback_html=True,
    )
    return contagem_pelos_resultados(
        n_jurisprudencias,
        resultados_por_pagina=RESULTS_PER_PAGE,
        totais_links=_last_page_links(doc),
        tribunal="TJPI",
    )


def cjsg_download_manager(
    inp: InputCJSGTJPI,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa o HTML da busca, uma string por página.

    A página além do total responde com o aviso de busca vazia; quando a menor
    página pedida passa de 1 e vem com ele, a página 1 é pedida só para ler o
    total, que vai para o aviso das páginas fora do intervalo.

    Args:
        inp: Filtros validados da busca, repassados a :func:`build_cjsg_params`.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Intervalo mínimo, em segundos, entre páginas.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.
        catalogos: As listas de opções já lidas pela instância do raspador; com ``None``, são lidas nesta busca.

    Raises:
        ValueError: ``relator``, ``classe`` ou ``orgao`` fora da lista do formulário, antes da busca, ou a
            menor página pedida não permite fixar o total de páginas
            (:func:`_contagem`).
        PaginaInesperadaError: Página dentro do total sem a contagem, sem
            jurisprudência ou repetindo as de outra.
    """
    intervalo = IntervaloEntrePedidos()  # o do laço, que separa também a lista e a página 1 pedida só para o total
    request_fn = intervalo.em_cada(sleep_time, request_fn)

    @functools.cache
    def _conferido() -> InputCJSGTJPI:
        # A lista é lida no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
        lidas = catalogos or CatalogosLidos()
        nomes = conferir_nomes(
            {filtro: getattr(inp, filtro) for filtro in FILTROS_PELO_NOME},
            lambda filtro: ler_lista(lidas, "formulário", filtro, lambda: _ler_catalogo(request_fn)),
            varios=False,
        ).nomes
        # O filtro em branco fica fora de ``nomes``, e da busca.
        return inp.model_copy(update={f: nomes[f][0] if f in nomes else None for f in FILTROS_PELO_NOME})

    def _get_page(pagina_1based: int) -> str:
        params = build_cjsg_params(_conferido(), page=pagina_1based)
        resp = request_fn("GET", BASE_URL, params=params, perfil="cjsg")
        resp.encoding = "utf-8"
        return resp.text

    paginas = inp.paginas_normalizadas
    primeira = menor_pagina(paginas)

    def _contagem_da_busca(html: str) -> Contagem:
        lida = _contagem(html)
        if primeira == 1 or lida.n_resultados:
            return lida
        # A página além do total traz o aviso de busca vazia, que conta 0; o total da busca sai da página 1.
        return _contagem(_get_page(1))

    return baixar_paginas_pedidas(
        paginas,
        _get_page,
        _contagem_da_busca,
        OpcoesDoLaco(
            tribunal="TJPI",
            ler_parcial=cjsg_parse_manager,
            sleep_time=sleep_time,
            itens_da_pagina=_jurisprudencias,
            itens="jurisprudências",
            retomada=retomada,
            intervalo=intervalo,
        ),
    )
