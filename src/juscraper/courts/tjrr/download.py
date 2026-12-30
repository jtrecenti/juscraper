"""Baixa a pesquisa de jurisprudência do TJRR, um formulário JSF/PrimeFaces."""
import hashlib
import html as html_lib
import json
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urljoin

from juscraper.common.cnj import clean_cnj, format_cnj
from juscraper.common.contagem_previa import anotar_total, contando
from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.core.download import (
    COLUNA_CAMINHO_INTEIRO_TEOR,
    RespostaSemPdfError,
    gravar_arquivo,
    mensagem_sem_pdf,
    tem_cabecalho_pdf,
)
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVOS_DEFINITIVOS,
    avisar_falhas,
    capturar_falha_do_item,
    falha_de_processo,
    falha_vira_linha,
    motivo_falha_ou_inesperada,
)
from juscraper.core.html import HtmlElement, anexar_json, css_first, css_select, element_text, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.lote import arquivo_sumiu
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    coleta_completa,
    exigir_pagina,
    extract_count_with_cascade,
    maior_pagina,
    pagina_pedida,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import (
    _ACORDAOS,
    _MONOCRATICAS,
    ID_DOS_PDFS,
    _parse_result_div,
    cjsg_parse_manager,
    linha_da_tabela,
)
from .schemas import InputCJSGTJRR

BASE_URL = "https://jurisprudencia.tjrr.jus.br/index.xhtml"
RESULTS_PER_PAGE = 10

_CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)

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
    ``CDATA`` (o PrimeFaces parte o bloco que contém ``]]>``).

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
    """Os campos do formulário JSF ``form_id`` com o valor padrão, como o navegador os manda.

    Sem os campos ocultos (como ``menuinicial:j_idt44_collapsed=true``), a
    busca com ``pesquisa`` vazia volta sem resultados. Serve ao ``menuinicial``
    (a busca) e ao ``formPesquisa`` (que a paginação ecoa, :func:`_paginate`).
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
    # Valor único vira escalar, para o urlencode mandar uma entrada por campo, como o navegador.
    return {k: (v[0] if len(v) == 1 else v) for k, v in defaults.items()}


_RELATOR_NOME_RE = re.compile(r"nomeRegimental:(.+?)\)\s*$")
# As três listas de relatores do formulário: segundo grau, Turma Recursal e
# magistrados aposentados e ex-convocados. Cada uma tem o próprio AJAX ``change``.
_LISTAS_DE_RELATORES = ("relatorList", "relatorList2", "relatorList3")


def _relatores(doc: HtmlElement) -> Opcoes[tuple[str, str]]:
    """Os magistrados do formulário pelo ``nomeRegimental``, com a lista e o valor opaco de cada um.

    O ``value`` das opções das três listas (:data:`_LISTAS_DE_RELATORES`) é um
    bean Java serializado, como
    ``MagistradoBPU(matricula:3010559, nomeRegimental:ALMIRO PADILHA)``; as
    opções deixam o usuário passar só o nome. O nome que aparecesse em duas
    listas (nenhum em 18/12/2026) marca as duas, pela regra de :class:`Opcoes`.
    """
    opcoes = []
    for lista in _LISTAS_DE_RELATORES:
        for tag in css_select(doc, f'input[name="menuinicial:{lista}"]'):
            value = tag.get("value") or ""
            if match := _RELATOR_NOME_RE.search(value):
                opcoes.append(Opcao(match.group(1).strip(), (lista, value)))
    return Opcoes(opcoes, rotulo="TJRR cjsg", filtro="relator", onde="no formulário")


def _classes(doc: HtmlElement) -> Opcoes[str]:
    """As "Espécies de Recurso" do formulário (``menuinicial:tipoClasseList``) pelo nome, com o código.

    A opção ``0``, em branco, é a do formulário sem classe e fica de fora.
    """
    opcoes = [
        Opcao(element_text(opt, " ", strip=True), opt.get("value", ""))
        for opt in css_select(doc, 'select[name="menuinicial:tipoClasseList"] option')
        if opt.get("value") not in (None, "", "0")
    ]
    return Opcoes(opcoes, rotulo="TJRR cjsg", filtro="classe", onde="no formulário")


def _orgaos(doc: HtmlElement) -> Opcoes[str]:
    """Os órgãos julgadores do formulário (``menuinicial:tipoOrgaoList``) pelo nome ou pelo código.

    O portal só entende o código: com o nome, devolve a busca sem o filtro, sem erro (25/12/2026, #1452).
    """
    nomes = {rotulo.get("for"): element_text(rotulo, " ", strip=True) for rotulo in css_select(doc, "label[for]")}
    opcoes = []
    for tag in css_select(doc, 'input[name="menuinicial:tipoOrgaoList"]'):
        codigo = tag.get("value") or ""
        opcoes.append(Opcao(nomes.get(tag.get("id")) or codigo, codigo, apelidos=(codigo,)))
    return Opcoes(
        opcoes,
        rotulo="TJRR cjsg",
        filtro="orgao_julgador",
        onde="no formulário",
        dica=f"As opções: {', '.join(opcao.nome for opcao in opcoes)}.",
    )


def _get_form_fields(request_fn: RequestFn) -> dict:
    """Baixa o formulário e lê o ViewState, os nomes dos campos e os valores padrão.

    O JSF gera ids como ``menuinicial:j_idt28``, que mudam com a página; os
    campos são achados por atributos estáveis (``id=consultaAtual``).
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
        "relatores": _relatores(doc),
        "classes": _classes(doc),
        "orgaos": _orgaos(doc),
    }


_VIEWSTATE_RE = re.compile(r'<update id="[^"]*javax\.faces\.ViewState[^"]*"><!\[CDATA\[(.*?)\]\]>', re.DOTALL)


def _viewstate_da_resposta(texto: str) -> str | None:
    """O ViewState novo de uma resposta parcial do JSF; ``None`` se ela não traz um."""
    novo = _VIEWSTATE_RE.search(texto)
    return novo.group(1) if novo else None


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


def _post_ajax(request_fn: RequestFn, fonte: str, evento: str, campos: dict, perfil: str = "cjsg") -> str:
    """O POST que o PrimeFaces dispara no ``evento`` do componente ``fonte``, com os ``campos`` do formulário."""
    data = {
        **campos,
        "javax.faces.partial.ajax": "true",
        "javax.faces.source": fonte,
        "javax.faces.partial.execute": fonte,
        "javax.faces.behavior.event": evento,
        "javax.faces.partial.event": evento,
    }
    resp = request_fn("POST", BASE_URL, data=data, headers=_HEADERS_AJAX, perfil=perfil)
    resp.encoding = "utf-8"
    return resp.text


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
    fonte = f"menuinicial:{lista}"
    campos = {
        "javax.faces.partial.render": "menuinicial:labelListaRelator",
        "menuinicial": "menuinicial",
        fonte: valores,
        "javax.faces.ViewState": viewstate,
    }
    resposta = _post_ajax(request_fn, fonte, "change", campos, perfil="formulario")
    exigir_pagina(resposta, _RELATORES_SELECIONADOS, url=BASE_URL)
    # A seleção fica no servidor: a busca com o ViewState de antes do AJAX
    # também vem filtrada (17/12/2026). O novo vale quando vem, como no navegador.
    return _viewstate_da_resposta(resposta) or viewstate


def _campos_de_data(inp: InputCJSGTJRR) -> dict[str, str]:
    """O intervalo de datas e o "Procedimento", que diz a que data ele se aplica.

    Com o "Procedimento" padrão ("TODOS"), o intervalo valia para as duas
    datas: em junho de 2025 vinham 58 páginas de acórdãos, contra 73 com
    ``JULGAMENTO`` e 70 com ``PUBLICACAO`` (18/12/2026), e
    ``data_julgamento_*`` perdia o que foi julgado no intervalo e publicado
    depois. O schema não deixa as duas datas juntas.
    """
    publicacao = inp.por_publicacao
    inicio = (inp.data_publicacao_inicio if publicacao else inp.data_julgamento_inicio) or ""
    fim = (inp.data_publicacao_fim if publicacao else inp.data_julgamento_fim) or ""
    campos = {"menuinicial:datainicial_input": inicio, "menuinicial:datafinal_input": fim}
    if inicio or fim:
        campos["menuinicial:tipoProcedimento"] = "PUBLICACAO" if publicacao else "JULGAMENTO"
    return campos


def _marcar_relatores(
    request_fn: RequestFn, viewstate: str, relator: list[str], relatores: Opcoes[tuple[str, str]]
) -> tuple[str, dict]:
    """Marca os relatores no servidor, lista por lista, e devolve o ViewState e os campos da busca.

    O navegador manda também os checkboxes marcados; o servidor vale-se da seleção do AJAX.
    """
    resolvidos = relatores.valores(relator)
    campos: dict[str, list[str]] = {}
    for lista in _LISTAS_DE_RELATORES:
        valores = [valor for lista_do_nome, valor in resolvidos if lista_do_nome == lista]
        if valores:
            viewstate = _selecionar_relatores(request_fn, viewstate, lista, valores)
            campos[f"menuinicial:{lista}"] = valores
    return viewstate, campos


def _search(request_fn: RequestFn, form_fields: dict, inp: InputCJSGTJRR) -> str:
    """Manda o formulário da busca e devolve o HTML da página 1.

    Args:
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        form_fields: Campos de :func:`_get_form_fields`.
        inp: Entrada validada da busca.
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
        data["menuinicial:tipoOrgaoList"] = form_fields["orgaos"].valores(inp.orgao_julgador)
    if inp.classe:
        # A "Espécie de Recurso" vai pelo código da opção, sem AJAX: "Apelação Cível" (44)
        # levou o 1º semestre de 2025 de 307 a 83 páginas, 20 de 20 linhas da classe (18/12/2026).
        data["menuinicial:tipoClasseList"] = form_fields["classes"].valor(inp.classe)
    if inp.relator:
        viewstate, campos = _marcar_relatores(request_fn, viewstate, inp.relator, form_fields["relatores"])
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
        PaginaInesperadaError: O paginador não aparece; assumir uma página só
            pararia o download na primeira.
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


# O JSF gera o trecho numérico do id da tabela (``formPesquisa:j_idtNNN:dataTablePesquisa``),
# que muda com a página (j_idt159 virou j_idt158 em 2026-06). Fixo, a paginação
# miraria um componente que não existe e toda página além da 1 viria vazia; por
# isso o id é lido da página 1, em cascata. O ``(?!\w)`` para antes de
# ``dataTablePesquisa2`` (a outra tabela) e de ``dataTablePesquisa_data`` (o tbody).
# ``{nome}`` é ``dataTablePesquisa`` (acórdãos) ou ``dataTablePesquisa2`` (monocráticas).
_DATATABLE_ID_SELECTORS: tuple[str, ...] = (
    r'id="(formPesquisa:j_idt\d+:{nome})(?!\w)',
    r"(formPesquisa:j_idt\d+:{nome})(?!\w)",
    r"(formPesquisa:[\w-]+:{nome})(?!\w)",
)


def _achar_datatable_id(html: str, nome: str) -> str | None:
    """O id JSF da tabela ``nome`` pela cascata de :data:`_DATATABLE_ID_SELECTORS`; ``None`` se a página não a tem."""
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
) -> tuple[str, str | None]:
    """Pede a página ``page`` da tabela ``datatable_id`` pelo AJAX de paginação do PrimeFaces.

    Devolve o HTML das linhas e o ViewState da resposta (``None`` se ela não
    traz um), que vale para os AJAX das linhas desta página (:func:`_pdfs`).

    O POST copia o do navegador: só com os parâmetros da tabela e o ViewState,
    o portal devolve sempre a página 1 (#287). O ``_first`` só vale com o
    ``formPesquisa`` inteiro (inclusive ``consultaAtual``), o evento ``page``,
    ``_skipChildren``/``_encodeFeature`` e o cabeçalho ``Faces-Request``.
    ``_first`` é absoluto e o ViewState é reaproveitável, então cada página
    sai do ``form`` da página 1 (:func:`_pagination_form`).
    """
    # O formulário inteiro, com os parâmetros da paginação por cima.
    campos = {
        **form,
        "javax.faces.partial.render": datatable_id,
        f"{datatable_id}_pagination": "true",
        f"{datatable_id}_first": str((page - 1) * RESULTS_PER_PAGE),
        f"{datatable_id}_rows": str(RESULTS_PER_PAGE),
        f"{datatable_id}_skipChildren": "true",
        f"{datatable_id}_encodeFeature": "true",
        "formPesquisa": "formPesquisa",
    }
    resposta = _post_ajax(request_fn, datatable_id, "page", campos)
    return _extract_cdata(resposta, datatable_id, page), _viewstate_da_resposta(resposta)


def _div_da_tabela(doc: HtmlElement, dtid: str, nome: str) -> HtmlElement:
    """O ``div`` da tabela ``nome``, cujo id a cascata leu como ``dtid``.

    A cascata de :func:`_achar_datatable_id` também acha o id fora de um
    atributo ``id`` (no script do PrimeFaces); se ele não é o do ``div``, vale
    o ``div`` cujo id termina em ``:<nome>``.

    Raises:
        PaginaInesperadaError: A página cita a tabela, mas não traz o ``div``
            dela, onde fica o paginador; o da página inteira pode ser o da
            outra tabela.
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
    """As tabelas de resultados da página 1, acórdãos antes, com o número de páginas de cada.

    O paginador de cada uma é lido dentro do elemento dela
    (:func:`_div_da_tabela`), e o id devolvido é o desse elemento. ``doc`` é o
    próprio ``html`` já lido.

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


# O PDF da monocrática: o AJAX ``tabChange`` do acordeão "INTEIRO TEOR" devolve
# nos ``args`` do PrimeFaces (``<extension type="args">``, com as aspas em
# ``&#34;``) a URL ``/documento?t=<token>``, que o ``jurisDocumento.carregarFrame``
# do portal põe no ``iframe``. O token só sai para a linha da página em que a
# tabela está no servidor, com o ViewState dela, e expira (com cerca de 70
# minutos deu HTTP 410; 24/12/2026). Depois de paginar, o AJAX de uma linha da
# página anterior devolveu, sem erro, o PDF de outro processo; por isso o
# download confere o número do processo no nome do arquivo (``Content-Disposition:
# ...; filename="InteiroTeor-<cnj>.pdf"``).
_ARGS_RE = re.compile(r'<extension[^>]*\btype="args"[^>]*>(.*?)</extension>', re.DOTALL)
_PROCESSO_NO_NOME_RE = re.compile(r"filename=\"?[^\";]*?(\d{20})")
PASTA_DOS_PDFS = "inteiro_teor"


class InteiroTeorIndisponivelError(RespostaSemPdfError):
    """O portal respondeu ao pedido do PDF da monocrática com outra coisa; nada é gravado (``nao_pdf``)."""


class _Monocratica(NamedTuple):
    """Uma monocrática da página, com o processo (só os dígitos) e os ids do acordeão "INTEIRO TEOR", se ele vem."""

    indice: str
    processo: str
    acordeao: str | None
    aba: str | None


def _monocraticas(html: str) -> list[_Monocratica]:
    """As monocráticas de ``html`` fora de segredo de justiça, que vem sem o acordeão do inteiro teor."""
    monocraticas = []
    for div in css_select(parse_html(html), 'div[id^="resultados"]'):
        linha = linha_da_tabela(div)
        if linha is None or linha[0] != _MONOCRATICAS or css_first(div, "span.segredoJustica") is not None:
            continue
        acordeao = css_first(div, "div.ui-accordion[id]")
        aba = None if acordeao is None else css_first(acordeao, 'div.ui-accordion-header[id$="_header"]')
        processo = clean_cnj(_parse_result_div(div).get("processo") or "")
        if acordeao is None or aba is None:
            monocraticas.append(_Monocratica(linha[1], processo, None, None))
        else:
            id_da_aba = str(aba.get("id")).removesuffix("_header")
            monocraticas.append(_Monocratica(linha[1], processo, str(acordeao.get("id")), id_da_aba))
    return monocraticas


def _url_do_pdf(request_fn: RequestFn, form: dict, monocratica: _Monocratica) -> tuple[str, str | None]:
    """Abre o acordeão do inteiro teor, como o clique, e devolve a URL do PDF e o ViewState da resposta.

    Raises:
        PaginaInesperadaError: A linha vem sem o acordeão, ou a resposta não
            traz ``documentoUrl`` nos ``args``.
    """
    acordeao, aba = monocratica.acordeao, monocratica.aba
    if acordeao is None or aba is None:
        raise PaginaInesperadaError(
            f"TJRR: a monocrática do processo {monocratica.processo}, fora de segredo de justiça, "
            'veio sem o acordeão "INTEIRO TEOR", de onde sai o PDF.',
            tribunal="TJRR",
            etapa="inteiro teor",
            url=BASE_URL,
        )
    campos = {
        **form,
        f"{acordeao}_newTab": aba,
        f"{acordeao}_tabindex": "0",
        f"{acordeao}_active": "0",
        "formPesquisa": "formPesquisa",
    }
    resposta = _post_ajax(request_fn, acordeao, "tabChange", campos)
    args = _ARGS_RE.search(resposta)
    url = json.loads(html_lib.unescape(args.group(1))).get("documentoUrl") if args else None
    if not url:
        raise PaginaInesperadaError(
            f"TJRR: o acordeão do inteiro teor da monocrática do processo {monocratica.processo} "
            "não devolveu a URL do PDF (documentoUrl).",
            tribunal="TJRR",
            etapa="inteiro teor",
            url=BASE_URL,
        )
    return urljoin(BASE_URL, url), _viewstate_da_resposta(resposta)


def _gravar_pdf(request_fn: RequestFn, url: str, monocratica: _Monocratica, pasta: Path) -> str:
    """Baixa o PDF de ``url``, confere que é do processo da linha e o grava; devolve o caminho.

    O nome leva o processo e o começo do sha256 do PDF: o portal não dá à
    decisão um código estável, e o índice da linha muda com a busca.

    Raises:
        InteiroTeorIndisponivelError: A resposta não é PDF.
        PaginaInesperadaError: O nome do arquivo não traz o processo da linha.
    """
    resp = request_fn("GET", url, headers=_HEADERS_DO_PORTAL, perfil="cjsg")
    if not tem_cabecalho_pdf(resp.content):
        raise InteiroTeorIndisponivelError(mensagem_sem_pdf("O TJRR", resp))
    nome = _PROCESSO_NO_NOME_RE.search(resp.headers.get("Content-Disposition", ""))
    if nome is None or nome.group(1) != monocratica.processo:
        raise PaginaInesperadaError(
            f"TJRR: o PDF pedido para a monocrática do processo {monocratica.processo} veio como "
            f"{resp.headers.get('Content-Disposition')!r}, sem o número dele; nada foi gravado.",
            tribunal="TJRR",
            etapa="inteiro teor",
            url=url,
        )
    destino = pasta / f"{monocratica.processo}_{hashlib.sha256(resp.content).hexdigest()[:16]}.pdf"
    return str(gravar_arquivo(resp.content, destino))


def _motivo_da_monocratica(exc: BaseException) -> str:
    """O motivo da falha do PDF de uma monocrática; a que encerra a coleta (disco, bloqueio) sobe como veio."""
    if not falha_vira_linha(exc):
        raise exc
    return motivo_falha_ou_inesperada(exc)


@dataclass
class _BaixarPdfs:
    """Baixa os PDFs das monocráticas de uma página, na sessão da busca (:meth:`__call__`).

    ``falhas`` junta as da busca inteira, para um aviso só no fim (:meth:`avisar_falhas`).
    """

    request_fn: RequestFn
    form: dict
    pasta: Path
    pedido: Callable[[], AbstractContextManager[object]]
    falhas: list[str] = field(default_factory=list)

    def __call__(self, html: str, viewstate: str | None) -> dict[str, dict]:
        """O caminho e o motivo de falha do PDF de cada monocrática de ``html``, pelo índice da linha.

        ``viewstate`` é o da resposta que trouxe ``html``; ``None`` vale o do ``form``.
        """
        form = self.form if viewstate is None else {**self.form, "javax.faces.ViewState": viewstate}
        pdfs = {}
        for monocratica in _monocraticas(html):
            caminho = None
            with capturar_falha_do_item(_motivo_da_monocratica) as falha:
                with self.pedido():
                    url, viewstate = _url_do_pdf(self.request_fn, form, monocratica)
                if viewstate is not None:
                    form = {**form, "javax.faces.ViewState": viewstate}
                with self.pedido():
                    caminho = _gravar_pdf(self.request_fn, url, monocratica, self.pasta)
            motivo = falha.motivo if falha.falhou else None
            if motivo:
                self.falhas.append(falha_de_processo(format_cnj(monocratica.processo, strict=False), motivo))
            pdfs[monocratica.indice] = {"caminho": caminho, "motivo": motivo}
        return pdfs

    def avisar_falhas(self) -> None:
        """O ``UserWarning`` das falhas da busca, um só, depois de gravadas as páginas."""
        avisar_falhas(
            self.falhas,
            "TJRRScraper.cjsg",
            "PDF(s) de decisão monocrática",
            "As linhas correspondentes saem com caminho_inteiro_teor None.",
        )


def _download_page(
    paginar: Callable[[int, str], tuple[str, str | None]],
    page: int,
    tables: list[tuple[str, int]],
    pedido: Callable[[], AbstractContextManager[object]],
    pdfs: _BaixarPdfs | None = None,
) -> str:
    """Baixa a página ``page`` (2+) de cada tabela que a tem e junta o HTML.

    ``paginar(page, datatable_id)`` é :func:`_paginate` com a sessão e o form
    da busca. Cada requisição de tabela sai dentro de ``pedido()``, o intervalo entre
    as requisições da busca. A tabela cujo paginador termina antes de
    ``page`` fica de fora; a página além do fim das duas não chega aqui,
    porque o laço a corta ao total. Com ``pdfs``, os PDFs das monocráticas
    são baixados logo depois da página delas, enquanto ela é a da tabela no
    servidor.
    """
    alvos = [dtid for dtid, n_pags in tables if page <= n_pags]
    partes, baixados = [], {}
    for dtid in alvos:
        with pedido():
            parte, viewstate = paginar(page, dtid)
        partes.append(parte)
        if pdfs is not None and dtid.endswith(f":{_MONOCRATICAS}"):
            baixados = pdfs(parte, viewstate)
    html = "".join(partes)
    return html if pdfs is None else anexar_json(html, ID_DOS_PDFS, baixados)


def _pagina_sem_os_pdfs(retomada: Retomada, numero: int) -> bool:
    """O ``refazer`` do laço: a página gravada com um PDF que sumiu ou com uma falha passageira.

    O token do PDF só sai na página da busca em que a linha está, e por isso
    a página inteira é refeita. A falha que se repete fica fora, como no laço
    de itens (:data:`~juscraper.core.failures.MOTIVOS_DEFINITIVOS`).
    """
    motivos = retomada.valores_gravados(numero, COLUNA_MOTIVO_FALHA)
    passageira = any(motivo and motivo not in MOTIVOS_DEFINITIVOS for motivo in motivos)
    return passageira or arquivo_sumiu(COLUNA_CAMINHO_INTEIRO_TEOR, retomada, numero)


def _pasta_dos_pdfs(diretorio: str | Path, retomada: Retomada | None) -> Path:
    """A pasta dos PDFs; com ``retomada``, absoluta, para que retomar de outra pasta corrente ache os gravados."""
    pasta = Path(diretorio) / PASTA_DOS_PDFS
    return pasta if retomada is None else pasta.absolute()


def _tabelas_com_paginas(primeira: str, doc: HtmlElement) -> list[tuple[str, int]]:
    """As tabelas de resultados da página 1, com o número de páginas de cada uma; levanta se não há nenhuma."""
    if tables := _datatables_with_pages(primeira, doc):
        return tables
    raise PaginaInesperadaError(
        "TJRR: a página de resultados não traz nenhuma tabela de resultados "
        f"({_ACORDAOS} ou {_MONOCRATICAS}); o total de páginas não pode ser lido.",
        tribunal="TJRR",
        etapa="contagem",
        pagina=1,
        url=BASE_URL,
    )


def _contar(primeira: str, request_fn: RequestFn, pedido: Callable[[], AbstractContextManager[object]]) -> None:
    """Entrega ao ``count_only`` o total de cada tabela, que o portal só dá em páginas.

    As páginas antes da última vêm cheias; as linhas da última saem dela, num pedido a mais por tabela com mais de
    uma página. A tabela de uma página só já veio na ``primeira``.
    """
    doc = parse_html(primeira)
    tables = _tabelas_com_paginas(primeira, doc)
    paginar = partial(_paginate, request_fn, _form_da_paginacao(doc, max(n for _, n in tables), None))
    linhas_da_primeira = _resultados(primeira)[1]
    for dtid, n_pags in tables:
        if n_pags == 1:
            nome = dtid.rsplit(":", 1)[-1]
            anotar_total(sum(tabela == nome for tabela, _ in linhas_da_primeira))
            continue
        with pedido():
            ultima, _ = paginar(n_pags, dtid)
        n_linhas = _resultados(ultima)[0]
        if not n_linhas:
            raise PaginaInesperadaError(
                f"TJRR: a página {n_pags}, a última da tabela {dtid}, veio sem resultados, e falta o total.",
                tribunal="TJRR",
                etapa="contagem",
                pagina=n_pags,
                url=BASE_URL,
            )
        anotar_total((n_pags - 1) * RESULTS_PER_PAGE + n_linhas)


def _form_da_paginacao(doc: HtmlElement, n_pags: int, pdfs: _BaixarPdfs | None) -> dict:
    """O form da página 1 que a paginação ecoa: o dos PDFs, se já lido, e nenhum sem página 2."""
    if pdfs is not None:
        return pdfs.form
    return _pagination_form(doc) if n_pags > 1 else {}


def cjsg_download_manager(
    inp: InputCJSGTJRR,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Baixa as páginas, uma string HTML por página, com a página ``n`` das duas tabelas.

    Args:
        inp: Entrada validada da busca. A página além do fim da tabela mais
            longa vai para o log ``juscraper.tjrr``, sem requisição.
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        sleep_time: Intervalo mínimo, em segundos, entre as requisições de
            paginação.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta, também quando só a página 1 é pedida.

    Raises:
        PaginaInesperadaError: Os casos listados no ``cjsg`` do raspador.
    """
    paginas = inp.paginas_normalizadas
    refazer = None if inp.diretorio is None else _pagina_sem_os_pdfs
    if coleta_completa(retomada, paginas, None, refazer=refazer):
        return []
    form_fields = _get_form_fields(request_fn)
    first_html = _search(request_fn, form_fields, inp)
    # O intervalo vale entre as requisições de tabela, em ``_download_page``, a partir da busca, que acabou de chegar.
    intervalo = IntervaloEntrePedidos.depois_de(first_html)
    exigir_pagina(first_html, _RESULTADOS, pagina=1, url=BASE_URL)
    if contando():
        _contar(first_html, request_fn, partial(intervalo.pedido, sleep_time))
        return []
    # Só a página 1: nada a contar nem a paginar. Com retomada, ela segue para
    # o laço comum, que a grava na pasta.
    so_a_1 = paginas is not None and maior_pagina(paginas) == 1 and retomada is None
    if so_a_1 and inp.diretorio is None:
        return [first_html]
    # A busca abre na página 1, e dela saem o total, o form das demais e o dos
    # PDFs: um parse só para os três.
    doc = parse_html(first_html)
    pedido = partial(intervalo.pedido, sleep_time)
    pdfs = None
    if inp.diretorio is not None:
        pdfs = _BaixarPdfs(request_fn, _pagination_form(doc), _pasta_dos_pdfs(inp.diretorio, retomada), pedido)
        # Os PDFs da página 1 saem antes de qualquer paginação, enquanto ela é a das tabelas no servidor. Com
        # retomada, saem também com a página 1 já gravada: se o total mudou, o laço a grava de novo desta.
        baixados = pdfs(first_html, None) if pagina_pedida(paginas, 1) else {}
        first_html = anexar_json(first_html, ID_DOS_PDFS, baixados)
        if so_a_1:
            pdfs.avisar_falhas()
            return [first_html]

    tables = _tabelas_com_paginas(first_html, doc)
    n_pags = max([1, *(n for _, n in tables)])
    form = _form_da_paginacao(doc, n_pags, pdfs)
    paginar = partial(_paginate, request_fn, form)

    def buscar(pagina: int) -> str:
        return _download_page(paginar, pagina, tables, pedido, pdfs)

    # Sem total de resultados: o paginador de cada tabela publica só o de
    # páginas, "(1 of N)", e a busca vazia também traz "(1 of 1)"; por isso a
    # página única sem linhas não se distingue dela.
    baixadas = baixar_paginas_pedidas(
        paginas,
        buscar,
        Contagem(n_pags=n_pags, n_resultados=None),
        OpcoesDoLaco(
            tribunal="TJRR",
            sleep_time=0,
            ler_parcial=cjsg_parse_manager,
            pagina_1=first_html,
            itens_da_pagina=_resultados,
            retomada=retomada,
            refazer=refazer,
        ),
    )
    if pdfs is not None:
        pdfs.avisar_falhas()
    return baixadas
