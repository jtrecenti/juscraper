"""Downloads raw results from the TJRR jurisprudence search (JSF/PrimeFaces)."""
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from functools import partial
from typing import TypeVar

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import HtmlElement, css_first, css_select, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.cnj import clean_cnj
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    exigir_pagina,
    extract_count_with_cascade,
    maior_pagina,
)
from juscraper.utils.texto import chave_de_comparacao

from .parse import _ACORDAOS, _MONOCRATICAS, cjsg_parse_manager
from .schemas import InputCJSGTJRR

BASE_URL = "https://jurisprudencia.tjrr.jus.br/index.xhtml"
RESULTS_PER_PAGE = 10

_CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)
_V = TypeVar("_V")

_FORMULARIO = PaginaEsperada(
    "TJRR",
    "formulário de busca",
    lambda doc: css_first(doc, "form#menuinicial") is not None,
    "o formulário de busca (menuinicial)",
    # Com a sessão JSF de uma busca anterior, o portal devolve a página de
    # resultados no lugar do formulário, e o POST seguinte traria os
    # resultados antigos em silêncio.
    "a sessão pode guardar uma busca anterior",
)
_RESULTADOS = PaginaEsperada(
    "TJRR",
    "cjsg",
    lambda html: re.search(r'<form[^>]*\bid="formPesquisa"', html),
    "a página de resultados (formPesquisa)",
    "o portal devolveu outra página no lugar da busca, como o formulário ou uma página de erro",
)
_RELATORES_SELECIONADOS = PaginaEsperada(
    "TJRR",
    "seleção de relator",
    lambda xml: '<update id="menuinicial:labelListaRelator">' in xml,
    "a resposta parcial JSF que confirma os relatores escolhidos",
    "sem ela, o servidor não guarda a seleção e a busca viria sem o filtro de relator",
)
_TABELA_ATUALIZADA = PaginaEsperada(
    "TJRR",
    "paginação",
    bool,
    "a resposta parcial JSF com a tabela pedida",
    "o portal não atualizou a tabela; a sessão JSF pode ter expirado",
)


def _extract_cdata(xml_text: str, datatable_id: str, pagina: int | None = None) -> str:
    """O HTML da tabela ``datatable_id`` numa resposta parcial do PrimeFaces.

    O HTML vem no ``<update id="<datatable_id>">``, em um ou mais blocos
    ``CDATA`` (o PrimeFaces parte o bloco que contém ``]]>``). Antes, a
    resposta que não era XML passava inteira e, sem o ``update`` da tabela,
    valia o maior bloco ``CDATA``: a página de sessão expirada ou o
    ``update`` de outro componente viravam página de resultados.

    Raises:
        PaginaInesperadaError: A resposta não traz o ``update`` da tabela.
    """
    updates = re.findall(rf'<update id="{re.escape(datatable_id)}">(.*?)</update>', xml_text, re.DOTALL)
    exigir_pagina(updates, _TABELA_ATUALIZADA, pagina=pagina, url=BASE_URL)
    return "".join(_CDATA_RE.findall("".join(updates)))


def _valor_campo_form(tag: HtmlElement) -> str | None:
    """Valor padrão de um campo de formulário, ou ``None`` para pular o campo."""
    ttype = (tag.get("type") or "").lower()
    if ttype in ("submit", "button", "image", "reset"):
        return None
    if ttype in ("checkbox", "radio"):
        return tag.get("value", "on") if "checked" in tag.attrib else None
    if tag.tag == "select":
        opt = css_first(tag, "option[selected]")
        if opt is None:
            opt = next(tag.iter("option"), None)
        return opt.get("value", "") if opt is not None else ""
    return tag.get("value", "")


def _collect_form_defaults(doc: HtmlElement, form_id: str = "menuinicial") -> dict:
    """Collect every default field on a JSF form (selected by ``form_id``).

    A browser submit includes every form input (with its default value),
    including hidden panel-collapsed flags like
    ``menuinicial:j_idt44_collapsed=true`` and ``menuinicial:tipoClasseList=0``.
    Dropping them makes the backend return zero results when searching
    with an empty ``pesquisa`` — the empty-term path only works when the
    full form context is preserved.

    Used for two forms: ``menuinicial`` (the initial search POST) and
    ``formPesquisa`` (the results page, whose full context the AJAX
    pagination POST must echo back — see :func:`_paginate`). Fields are
    matched by name prefix, which equals ``form_id`` for both forms.
    """
    defaults: dict[str, list] = {}
    form = css_first(doc, f"form#{form_id}")
    raiz = doc if form is None else form
    for tag in raiz.iter("input", "select", "textarea"):
        name = tag.get("name")
        if not name or not name.startswith(form_id):
            continue
        value = _valor_campo_form(tag)
        if value is not None:
            defaults.setdefault(name, []).append(value)
    # Collapse single-value lists to scalars so urlencode emits one
    # entry per field (matches what a browser POST produces).
    return {k: (v[0] if len(v) == 1 else v) for k, v in defaults.items()}


_RELATOR_NOME_RE = re.compile(r"nomeRegimental:(.+?)\)\s*$")
# As três listas de relatores do formulário: segundo grau, Turma Recursal e
# magistrados aposentados e ex-convocados. Cada uma tem o próprio AJAX ``change``.
_LISTAS_DE_RELATORES = ("relatorList", "relatorList2", "relatorList3")


def _collect_relator_map(doc: HtmlElement) -> dict[str, tuple[str, str]]:
    """Map each magistrado's ``nomeRegimental`` to its list and opaque form value.

    O backend TJRR expoe o filtro de relator em três PrimeFaces
    ``SelectManyCheckbox`` (:data:`_LISTAS_DE_RELATORES`). Cada option
    tem como ``value`` um entity bean Java serializado, por exemplo::

        br.jus.tjrr.bpu.domain.model.MagistradoBPU(matricula:3010559, nomeRegimental:ALMIRO PADILHA)

    Para a API publica aceitar o nome regimental ("ALMIRO PADILHA") em
    vez do bean opaco, parseamos o GET inicial (ja baixado para
    descoberta de ViewState) e entregamos o mapa para ``_search`` via
    ``form_fields["relator_map"]``. O nome que aparecesse em duas listas
    (nenhum em 18/12/2026) fica com a primeira.
    """
    mapping: dict[str, tuple[str, str]] = {}
    for lista in _LISTAS_DE_RELATORES:
        for tag in css_select(doc, f'input[name="menuinicial:{lista}"]'):
            value = tag.get("value") or ""
            match = _RELATOR_NOME_RE.search(value)
            if match:
                mapping.setdefault(match.group(1).strip(), (lista, value))
    return mapping


def _collect_classe_map(doc: HtmlElement) -> dict[str, str]:
    """O nome de cada "Espécie de Recurso" (``menuinicial:tipoClasseList``) ao seu código.

    A opção ``0``, em branco, é a do formulário sem classe e fica de fora.
    """
    return {
        (opt.text or "").strip(): opt.get("value", "")
        for opt in css_select(doc, 'select[name="menuinicial:tipoClasseList"] option')
        if opt.get("value") not in (None, "", "0")
    }


def _get_form_fields(request_fn: RequestFn) -> dict:
    """Fetch the initial page and discover JSF field names and defaults.

    JSF auto-generates component IDs like ``menuinicial:j_idt28`` that
    shift whenever components are added or reordered server-side. We
    look dynamic fields up by their stable attributes
    (``id=consultaAtual`` for the search input) and snapshot every form
    default so the POST matches what a browser would send.
    """
    resp = request_fn("GET", BASE_URL, perfil="formulario")
    doc = exigir_pagina(parse_html(resp.text), _FORMULARIO, url=BASE_URL)
    vs_input = css_first(doc, 'input[name="javax.faces.ViewState"]')
    if vs_input is None:
        raise RuntimeError("Could not find ViewState on TJRR page.")
    pesq = css_first(doc, "#consultaAtual")
    if pesq is None or not pesq.get("name"):
        raise RuntimeError("Could not find TJRR pesquisa input (id=consultaAtual).")
    submit_name = None
    for btn in doc.iter("button"):
        name = btn.get("name") or ""
        if name.startswith("menuinicial:j_idt") and not name.startswith("menuinicial:btn_"):
            submit_name = name
            break
    return {
        "viewstate": str(vs_input.get("value") or ""),
        "pesquisa_name": pesq.get("name"),
        "submit_name": submit_name,
        "defaults": _collect_form_defaults(doc),
        "relator_map": _collect_relator_map(doc),
        "classe_map": _collect_classe_map(doc),
    }


def _resolver_nomes(nomes: list[str], mapa: dict[str, _V], rotulo: str) -> list[_V]:
    """Resolve os nomes digitados pelo usuário nos valores que o formulário espera.

    Serve ao relator (nome regimental -> lista e bean serializado) e à classe
    (nome da espécie de recurso -> código da opção). ``rotulo`` nomeia o
    filtro nas mensagens.

    Match e exato entre as chaves de
    :func:`~juscraper.utils.texto.chave_de_comparacao` — o usuario pode
    digitar ``"cristovao suter"``, ``"Cristóvão  Suter "`` ou
    ``"CRISTÓVÃO SUTER"`` e bate com o mesmo magistrado. Continua sendo
    igualdade (nao fuzzy/substring), entao nao ha risco de bater dois
    nomes pelo primeiro componente. ``ValueError`` lista os nomes
    **canonicos** (como no formulário) para o usuario corrigir.

    Se dois nomes do form chegarem a mesma chave, o nome digitado exatamente
    como no form escolhe o seu; fora disso, ``ValueError`` lista os dois, em
    vez de escolher um em silencio.
    """
    por_chave: dict[str, list[str]] = {}
    for nome in mapa:
        por_chave.setdefault(chave_de_comparacao(nome), []).append(nome)
    resolvidos: list[_V] = []
    desconhecidos: list[str] = []
    for nome in nomes:
        candidatos = [nome] if nome in mapa else por_chave.get(chave_de_comparacao(nome), [])
        if len(candidatos) > 1:
            raise ValueError(
                f"{rotulo} {nome!r} ambiguo no TJRR: corresponde a {candidatos}. "
                "Passe o nome exatamente como no form."
            )
        if candidatos:
            resolvidos.append(mapa[candidatos[0]])
        else:
            desconhecidos.append(nome)
    if desconhecidos:
        disponiveis = ", ".join(sorted(mapa)) or "(nenhum encontrado no form)"
        raise ValueError(
            f"{rotulo} desconhecido(s) no TJRR: {desconhecidos}. Nomes disponiveis: {disponiveis}."
        )
    return resolvidos


_VIEWSTATE_RE = re.compile(r'<update id="[^"]*javax\.faces\.ViewState[^"]*"><!\[CDATA\[(.*?)\]\]>', re.DOTALL)
_HEADERS_DO_PORTAL = {
    "Origin": "https://jurisprudencia.tjrr.jus.br",
    "Referer": "https://jurisprudencia.tjrr.jus.br/",
}
_HEADERS_AJAX = {
    **_HEADERS_DO_PORTAL,
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Faces-Request": "partial/ajax",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/xml, text/xml, */*; q=0.01",
}


def _selecionar_relatores(request_fn: RequestFn, viewstate: str, lista: str, valores: list[str]) -> str:
    """Marca os relatores de ``lista`` no servidor, como o ``change`` do checkbox, e devolve o ViewState novo.

    O servidor guarda a seleção de cada lista de relatores
    (:data:`_LISTAS_DE_RELATORES`) só pelo AJAX que o PrimeFaces dispara a
    cada clique no checkbox dela, e ignora o campo no POST da busca. Sem ele,
    ``ALMIRO PADILHA`` no 1º semestre de 2025 trazia as 54 e 13 páginas da
    busca sem filtro, com 3 de 20 linhas dele; com ele, 7 e 5 páginas, 20 de
    20 linhas (17 e 18/12/2026). O mesmo vale para as listas da Turma
    Recursal e dos aposentados e ex-convocados, e a seleção de uma lista
    soma-se à das outras ("ALMIRO PADILHA OU CÉSAR HENRIQUE ALVES", 18/12/2026).

    Raises:
        PaginaInesperadaError: A resposta não confirma a seleção (sem o
            ``update`` de ``menuinicial:labelListaRelator``).
    """
    data = {
        "javax.faces.partial.ajax": "true",
        "javax.faces.source": f"menuinicial:{lista}",
        "javax.faces.partial.execute": f"menuinicial:{lista}",
        "javax.faces.partial.render": "menuinicial:labelListaRelator",
        "javax.faces.behavior.event": "change",
        "javax.faces.partial.event": "change",
        "menuinicial": "menuinicial",
        f"menuinicial:{lista}": valores,
        "javax.faces.ViewState": viewstate,
    }
    resp = request_fn("POST", BASE_URL, data=data, headers=_HEADERS_AJAX, perfil="formulario")
    resp.encoding = "utf-8"
    exigir_pagina(resp.text, _RELATORES_SELECIONADOS, url=BASE_URL)
    # A seleção fica no servidor: a busca com o ViewState de antes do AJAX
    # também vem filtrada (17/12/2026). O novo vale quando vem, como no navegador.
    novo = _VIEWSTATE_RE.search(resp.text)
    return novo.group(1) if novo else viewstate


def _campos_de_data(inp: InputCJSGTJRR) -> dict[str, str]:
    """O intervalo de datas e o "Procedimento", que diz a que data ele se aplica.

    Com o "Procedimento" padrão ("TODOS"), o intervalo valia para as duas
    datas: em junho de 2025 vinham 58 páginas de acórdãos, contra 73 com
    ``JULGAMENTO`` e 70 com ``PUBLICACAO`` (18/12/2026), e
    ``data_julgamento_*`` perdia o que foi julgado no intervalo e publicado
    depois. O schema não deixa as duas datas juntas.
    """
    if inp.data_publicacao_inicio or inp.data_publicacao_fim:
        inicio, fim, procedimento = inp.data_publicacao_inicio, inp.data_publicacao_fim, "PUBLICACAO"
    elif inp.data_julgamento_inicio or inp.data_julgamento_fim:
        inicio, fim, procedimento = inp.data_julgamento_inicio, inp.data_julgamento_fim, "JULGAMENTO"
    else:
        return {"menuinicial:datainicial_input": "", "menuinicial:datafinal_input": ""}
    return {
        "menuinicial:datainicial_input": inicio or "",
        "menuinicial:datafinal_input": fim or "",
        "menuinicial:tipoProcedimento": procedimento,
    }


def _marcar_relatores(request_fn: RequestFn, viewstate: str, relator: list[str], relator_map: dict) -> tuple[str, dict]:
    """Marca os relatores no servidor, lista por lista, e devolve o ViewState e os campos da busca.

    O navegador manda também os checkboxes marcados; o servidor vale-se da seleção do AJAX.
    """
    resolvidos = _resolver_nomes(relator, relator_map, "Relator")
    campos: dict[str, list[str]] = {}
    for lista in _LISTAS_DE_RELATORES:
        valores = [valor for lista_do_nome, valor in resolvidos if lista_do_nome == lista]
        if valores:
            viewstate = _selecionar_relatores(request_fn, viewstate, lista, valores)
            campos[f"menuinicial:{lista}"] = valores
    return viewstate, campos


def _search(request_fn: RequestFn, form_fields: dict, inp: InputCJSGTJRR) -> str:
    """Submit the search form and return the HTML response.

    Args:
        request_fn: HTTP callable que faz retry + raise_for_status.
        form_fields: Campos descobertos por :func:`_get_form_fields`.
        inp: Entrada validada da busca; as datas já no formato do backend.
    """
    data: dict = dict(form_fields.get("defaults", {}))
    data["menuinicial"] = "menuinicial"
    data[form_fields["pesquisa_name"]] = inp.pesquisa
    # O campo aceita o número com ou sem máscara (18/12/2026); vai só com os dígitos.
    data["menuinicial:numProcesso"] = clean_cnj(inp.numero_processo or "")
    data.update(_campos_de_data(inp))
    viewstate = form_fields["viewstate"]
    if form_fields.get("submit_name"):
        data[form_fields["submit_name"]] = ""
    if inp.orgao_julgador:
        data["menuinicial:tipoOrgaoList"] = list(inp.orgao_julgador)
    if inp.classe:
        # A "Espécie de Recurso" vai pelo código da opção, sem AJAX: "Apelação Cível" (44)
        # levou o 1º semestre de 2025 de 292 a 82 páginas, 20 de 20 linhas da classe (18/12/2026).
        data["menuinicial:tipoClasseList"] = _resolver_nomes([inp.classe], form_fields["classe_map"], "Classe")[0]
    if inp.relator:
        viewstate, campos = _marcar_relatores(request_fn, viewstate, list(inp.relator), form_fields["relator_map"])
        data.update(campos)
    data["javax.faces.ViewState"] = viewstate

    headers = {**_HEADERS_DO_PORTAL, "Content-Type": "application/x-www-form-urlencoded"}
    resp = request_fn("POST", BASE_URL, data=data, headers=headers, perfil="cjsg")
    resp.encoding = "utf-8"
    return resp.text


_PAGINATION_CSS_SELECTORS: tuple[str, ...] = ("span.ui-paginator-current",)
_PAGINATION_REGEXES: tuple[re.Pattern[str], ...] = (
    re.compile(r"of\s+(\d+)\)", re.IGNORECASE),
    re.compile(r"de\s+(\d+)\)", re.IGNORECASE),
)


def _get_total_pages(html: str | HtmlElement) -> int:
    """Lê o total de páginas no paginador PrimeFaces da tabela.

    O paginador aparece também na busca vazia, com "(1 of 1)".

    Raises:
        PaginaInesperadaError: Quando o paginador não aparece (markup novo), em
            vez de assumir uma página só e parar o download na primeira. Herda
            de ``ValueError``, o erro levantado antes dela.
    """
    n = extract_count_with_cascade(
        html,
        css_selectors=_PAGINATION_CSS_SELECTORS,
        regex_patterns=_PAGINATION_REGEXES,
    )
    if n is None:
        raise PaginaInesperadaError(
            "TJRR: a tabela de resultados não traz o paginador (span.ui-paginator-current); "
            "o total de páginas não pode ser determinado sem estimar.",
            tribunal="TJRR",
            etapa="contagem",
        )
    return n


# JSF auto-generates the numeric segment of the results datatable id
# (``formPesquisa:j_idtNNN:dataTablePesquisa``) and it shifts whenever the
# page's component tree changes server-side (observed drift j_idt159 -> j_idt158
# in 2026-06). Hardcoding it silently breaks pagination: the AJAX POST targets a
# component that no longer exists and the backend replies with an opaque,
# unparseable partial-response, so every page past the first yields zero rows.
# Discover it from the rendered results page instead, in cascade, as
# ``docs/_dev/contagem-e-conferencia.md`` asks for
# counts. The ``(?!\w)``
# lookahead stops the match before ``dataTablePesquisa2`` (the second, distinct
# results table) and ``dataTablePesquisa_data`` (the tbody), pinning the base id.
# ``{nome}`` é o nome da tabela: ``dataTablePesquisa`` (acórdãos) ou
# ``dataTablePesquisa2`` (decisões monocráticas, issue #319).
_DATATABLE_ID_SELECTORS: tuple[str, ...] = (
    r'id="(formPesquisa:j_idt\d+:{nome})(?!\w)',
    r"(formPesquisa:j_idt\d+:{nome})(?!\w)",
    r"(formPesquisa:[\w-]+:{nome})(?!\w)",
)


def _extract_datatable_id(html: str, nome: str = _ACORDAOS) -> str:
    """Discover the JSF id of a results datatable from the rendered page.

    Cascade of selectors (most specific first) so a change in how the id is
    surfaced does not silently fall back to a stale hardcoded value. ``nome``
    escolhe a tabela; o id de cada uma é procurado por conta própria.
    """
    dtid = _achar_datatable_id(html, nome)
    if dtid is None:
        raise RuntimeError(
            "Could not find the results datatable id "
            f"(formPesquisa:j_idtNNN:{nome}) on the TJRR results page."
        )
    return dtid


def _achar_datatable_id(html: str, nome: str) -> str | None:
    """O id da tabela ``nome`` pela cascata de :func:`_extract_datatable_id`; ``None`` quando a página não a tem."""
    for pattern in _DATATABLE_ID_SELECTORS:
        match = re.search(pattern.replace("{nome}", nome), html)
        if match:
            return match.group(1)
    return None


def _pagination_form(doc: HtmlElement) -> dict:
    """Lê da página 1 o form de resultados que cada POST de paginação ecoa.

    Devolve os campos de ``formPesquisa`` com o ``javax.faces.ViewState``.
    O ViewState do TJRR é reaproveitável (veja :func:`_paginate`), então o
    form da página 1 é lido uma vez só para todas as requisições.
    """
    vs_input = css_first(doc, 'input[name="javax.faces.ViewState"]')
    if vs_input is None or vs_input.get("value") is None:
        raise RuntimeError("Could not find ViewState for pagination.")
    form = _collect_form_defaults(doc, form_id="formPesquisa")
    form["javax.faces.ViewState"] = vs_input.get("value")
    return form


def _paginate(
    request_fn: RequestFn,
    form: dict,
    page: int,
    datatable_id: str,
) -> str:
    """Navigate to a specific page via PrimeFaces AJAX pagination.

    Replicates a browser's "next page" POST faithfully. A minimal payload
    (datatable params + ViewState only) is silently ignored by the TJRR
    backend, which keeps returning page 1 — verified live (issue #287,
    layer 2). The backend honours the ``_first`` offset only when the POST
    carries the *full* ``formPesquisa`` form context (notably
    ``consultaAtual``, the search term), the PrimeFaces ``page`` behavior
    event, the datatable feature flags (``_skipChildren``/``_encodeFeature``)
    and the ``Faces-Request: partial/ajax`` header — exactly what the
    browser sends.

    ``_first`` is an absolute offset and the TJRR ViewState is reusable, so
    each page is fetched independently from the page-1 ``form`` (see
    :func:`_pagination_form`) — no need to thread the ViewState returned by
    each partial-response.

    A página de resultados mostra duas tabelas, cada uma com paginador
    próprio: ``dataTablePesquisa`` (acórdãos) e ``dataTablePesquisa2``
    (decisões monocráticas). ``datatable_id`` escolhe qual paginar; a
    segunda aceita o mesmo payload, conferido ao vivo (#319).
    """
    rows = RESULTS_PER_PAGE
    first = (page - 1) * rows

    # Echo the whole results form, then overlay the AJAX pagination params.
    data = {
        **form,
        "javax.faces.partial.ajax": "true",
        "javax.faces.source": datatable_id,
        "javax.faces.partial.execute": datatable_id,
        "javax.faces.partial.render": datatable_id,
        "javax.faces.behavior.event": "page",
        "javax.faces.partial.event": "page",
        f"{datatable_id}_pagination": "true",
        f"{datatable_id}_first": str(first),
        f"{datatable_id}_rows": str(rows),
        f"{datatable_id}_skipChildren": "true",
        f"{datatable_id}_encodeFeature": "true",
        "formPesquisa": "formPesquisa",
    }

    resp = request_fn("POST", BASE_URL, data=data, headers=_HEADERS_AJAX, perfil="cjsg")
    resp.encoding = "utf-8"
    return _extract_cdata(resp.text, datatable_id, page)


def _div_da_tabela(doc: HtmlElement, dtid: str, nome: str) -> HtmlElement:
    """O ``div`` da tabela ``nome``, cujo id a cascata leu como ``dtid``.

    A cascata de :func:`_extract_datatable_id` também acha o id fora de um
    atributo ``id`` (no script do PrimeFaces); se ele não é o do ``div``, vale
    o ``div`` cujo id termina em ``:<nome>``.

    Raises:
        PaginaInesperadaError: A página cita a tabela, mas não traz o ``div``
            dela, onde fica o paginador. Antes, a contagem lia o primeiro
            paginador da página inteira, que pode ser o da outra tabela: com
            "(1 of 41)" das monocráticas no lugar de 65 acórdãos, as páginas
            42 a 65 se perdiam sem erro.
    """
    div = css_first(doc, f'[id="{dtid}"]')
    if div is None:
        padrao = re.compile(rf"^formPesquisa:[\w-]+:{nome}$")
        div = next((el for el in css_select(doc, "[id]") if padrao.match(el.get("id") or "")), None)
    if div is None:
        raise PaginaInesperadaError(
            f"TJRR: a página de resultados cita a tabela {dtid}, mas não traz o elemento dela, "
            "onde fica o paginador; o total de páginas da tabela não pode ser lido.",
            tribunal="TJRR",
            etapa="contagem",
        )
    return div


def _datatables_with_pages(html: str, doc: HtmlElement) -> list[tuple[str, int]]:
    """Lista as tabelas de resultados da página 1 com o número de páginas de cada.

    A de acórdãos (``dataTablePesquisa``) vem primeiro; a de decisões
    monocráticas (``dataTablePesquisa2``), quando a página a mostra. Cada
    tabela tem paginador próprio, lido dentro do elemento dela
    (:func:`_div_da_tabela`), e o id devolvido é o desse elemento. Página sem
    tabela de resultados devolve ``[]``. ``doc`` é o próprio ``html`` já
    parseado.

    Raises:
        PaginaInesperadaError: A tabela é citada sem o elemento dela, ou o
            elemento vem sem o paginador.
    """
    tables = []
    for nome in (_ACORDAOS, _MONOCRATICAS):
        # Sem a tabela, a página não tem esse tipo de decisão. Um ``except RuntimeError`` aqui
        # engoliria também o ``PaginaInesperadaError`` (subclasse de ``RuntimeError``) do mesmo laço.
        dtid = _achar_datatable_id(html, nome)
        if dtid is None:
            continue
        div = _div_da_tabela(doc, dtid, nome)
        tables.append((str(div.get("id") or ""), _get_total_pages(div)))
    return tables


# Os botões de cada linha levam a tabela e o índice absoluto da linha no id
# (``formPesquisa:j_idt155:dataTablePesquisa2:10:j_idt222``), na página 1 e nas
# respostas parciais.
_LINHA_RE = re.compile(rf'id="formPesquisa:[\w-]+:({_ACORDAOS}|{_MONOCRATICAS}):(\d+):')
# Como o parser, que lê os ``div`` cujo id começa com ``resultados``.
_RESULTADO_RE = re.compile(r'<div id="resultados')


def _resultados(html: str) -> tuple[int, set[tuple[str, str]]]:
    """Os resultados (``div#resultadosN``) de uma página, das duas tabelas, e o ``(tabela, índice da linha)`` deles."""
    return len(_RESULTADO_RE.findall(html)), set(_LINHA_RE.findall(html))


def _download_page(
    request_fn: RequestFn,
    form: dict,
    page: int,
    tables: list[tuple[str, int]],
    pedido: Callable[[], AbstractContextManager[object]],
) -> str:
    """Baixa a página ``page`` (2+) de cada tabela que a tem e junta o HTML.

    Cada requisição de tabela sai dentro de ``pedido()``, o intervalo entre
    as requisições da busca. A tabela cujo paginador termina antes de
    ``page`` fica de fora; a página além do fim das duas não chega aqui,
    porque o laço a corta ao total.
    """
    alvos = [dtid for dtid, n_pags in tables if page <= n_pags]
    partes = []
    for dtid in alvos:
        with pedido():
            partes.append(_paginate(request_fn, form, page, dtid))
    return "".join(partes)


def cjsg_download_manager(
    inp: InputCJSGTJRR,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Download raw HTML results from the TJRR jurisprudence search.

    Returns a list of raw HTML strings (one per page).

    Cada página traz até ``RESULTS_PER_PAGE`` acórdãos e até
    ``RESULTS_PER_PAGE`` decisões monocráticas: as duas tabelas de
    resultados são paginadas juntas, a página ``n`` de uma com a página
    ``n`` da outra. Com ``paginas=None``, o download vai até o fim da
    tabela mais longa.

    Args:
        inp: Entrada validada da busca: termo, filtros e ``paginas``
            (1-based). A página além do fim da tabela mais longa vai para o
            log ``juscraper.tjrr``, sem requisição.
        request_fn: HTTP callable que faz retry + raise_for_status — em uso
            normal e ``TJRRScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff para 429/5xx.
        sleep_time: Intervalo mínimo (em segundos) do fim de uma requisição
            ao começo de cada requisição de paginação. Default 1.0; o client
            normalmente passa ``self.sleep_time`` herdado de ``HTTPScraper``.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta, também quando só a página 1 é pedida.

    Raises:
        PaginaInesperadaError: O servidor não confirma os relatores
            escolhidos, ou a resposta da busca não é a página de resultados
            (formulário, página de erro). Com páginas além da 1:
            a página de resultados não traz tabela, uma tabela vem sem o
            elemento dela ou sem o paginador (markup novo), a resposta
            parcial de uma página não traz a tabela pedida, ou uma página
            dentro do total vem sem resultados ou repete outra. Herda de
            ``ValueError`` e ``RuntimeError``, os erros levantados antes dela.
    """
    form_fields = _get_form_fields(request_fn)
    first_html = _search(request_fn, form_fields, inp)
    # O intervalo vale entre as requisições de tabela, em ``_download_page``, a partir da busca, que acabou de chegar.
    intervalo = IntervaloEntrePedidos()
    intervalo.marcar_pedido()
    paginas = inp.paginas_normalizadas
    exigir_pagina(first_html, _RESULTADOS, pagina=1, url=BASE_URL)
    if paginas is not None and maior_pagina(paginas) == 1 and retomada is None:
        # Só a página 1: nada a contar nem a paginar. Com retomada, ela segue
        # para o laço comum, que a grava na pasta.
        return [first_html]

    # A busca abre na página 1, e dela saem o total e o form das demais: um
    # parse só para os dois.
    doc = parse_html(first_html)
    tables = _datatables_with_pages(first_html, doc)
    if not tables:
        raise PaginaInesperadaError(
            "TJRR: a página de resultados não traz nenhuma tabela de resultados "
            f"({_ACORDAOS} ou {_MONOCRATICAS}); o total de páginas não pode ser lido.",
            tribunal="TJRR",
            etapa="contagem",
            pagina=1,
            url=BASE_URL,
        )
    n_pags = max([1, *(n for _, n in tables)])
    form = _pagination_form(doc) if n_pags > 1 else {}

    def buscar(pagina: int) -> str:
        return _download_page(request_fn, form, pagina, tables, partial(intervalo.pedido, sleep_time))

    # Sem total de resultados: o paginador de cada tabela publica só o de
    # páginas, "(1 of N)", e a busca vazia também traz "(1 of 1)"; por isso a
    # página única sem linhas não se distingue dela.
    return baixar_paginas_pedidas(
        paginas,
        buscar,
        Contagem(n_pags=n_pags, n_resultados=None),
        tribunal="TJRR",
        sleep_time=0,
        ler_parcial=cjsg_parse_manager,
        pagina_1=first_html,
        itens_da_pagina=_resultados,
        retomada=retomada,
    )
