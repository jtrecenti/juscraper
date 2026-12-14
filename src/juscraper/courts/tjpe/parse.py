"""Parse raw HTML results from the TJPE jurisprudence search."""

import re

import pandas as pd

from juscraper.core.exceptions import BuscaRecusadaError, PaginaInesperadaError
from juscraper.core.html import HtmlElement, css_select, element_text, find_parent, parse_html
from juscraper.core.parse_utils import coerce_br_date_columns

from .schemas import TipoDecisao

FIELD_MAP = {
    "Processo": "processo",
    "Classe CNJ": "classe",
    "Assunto CNJ": "assunto",
    "Relator(a)": "relator",
    "Órgão Julgador": "orgao_julgador",
    "Data de Julgamento": "data_julgamento",
    "Data da Publicação/Fonte": "data_publicacao",
    "Data da Publicação": "data_publicacao",
    "Ementa": "ementa",
    "Acórdão": "acordao",
    "Decisão": "decisao",
    "Meio de Tramitação": "meio_tramitacao",
}


# A lista de resultados é a tabela ``<form>:resultadoDataTable``, na página 1
# e em cada resposta AJAX da paginação.
_TABELA_DA_LISTA = re.compile(r'id="[\w-]+:resultadoDataTable"')


def is_results_page(html: str) -> bool:
    """Diz se a resposta traz a lista de resultados (a tabela ``<form>:resultadoDataTable``).

    Vale para a página de resultados e para a resposta AJAX de cada página.
    """
    return _TABELA_DA_LISTA.search(html) is not None


def mensagens_de_validacao(html: str | HtmlElement) -> str | None:
    """As mensagens de validação do JSF que o formulário traz de volta; ``None`` sem elas.

    Com um campo que o portal não aceita, o POST devolve o formulário com a
    mensagem em ``span.rich-messages-label``, como em
    ``formPesquisaJurisprudencia:selectRelator: Erro de validação: informação
    inválida.`` (relator fora do dropdown, 01/12/2026).
    """
    doc = parse_html(html)
    rotulos = css_select(doc, "span.rich-messages-label")
    textos = [element_text(rotulo, " ", strip=True) for rotulo in rotulos]
    return " ".join(texto for texto in textos if texto) or None


def recusa_da_busca(html: str, soup: HtmlElement | None = None) -> str | None:
    """A mensagem de validação da página de recusa; ``None`` na lista de resultados ou sem a mensagem.

    O formulário de volta com a mensagem (:func:`mensagens_de_validacao`) é a
    recusa, que o download e o parse levantam como ``BuscaRecusadaError``. Na
    lista, uma mensagem do JSF ao lado das decisões não é recusa.

    Args:
        html: A página.
        soup: A página já parseada, para não parsear de novo.
    """
    if is_results_page(html):
        return None
    return mensagens_de_validacao(html if soup is None else soup)


# Cada célula de um documento da lista leva no id o índice dele na tabela
# (``j_id81:resultadoDataTable:6:j_id130``): a dos campos, a do título e a dos
# botões, com o link "Íntegra do Acórdão" (``...:6:inteiroTeor``).
CELULA_DO_DOCUMENTO = re.compile(r":resultadoDataTable:(\d+):")
_URL_DO_PORTAL = "https://www.tjpe.jus.br"


def _indice_na_tabela(elemento: HtmlElement) -> str | None:
    """O índice do documento na tabela da lista, pela célula que contém ``elemento``; ``None`` fora dela."""
    atual = elemento.getparent()
    while atual is not None:
        if atual.tag == "td":
            achado = CELULA_DO_DOCUMENTO.search(atual.get("id") or "")
            if achado:
                return achado.group(1)
        atual = atual.getparent()
    return None


def _urls_do_inteiro_teor(doc: HtmlElement) -> dict[str, str]:
    """O link "Íntegra do Acórdão" de cada documento, pelo índice dele na tabela."""
    urls: dict[str, str] = {}
    for link in css_select(doc, 'a[href*="downloadInteiroTeor"]'):
        if (indice := _indice_na_tabela(link)) is not None:
            href = link.get("href") or ""
            urls.setdefault(indice, _URL_DO_PORTAL + href if href.startswith("/") else href)
    return urls


def _tabelas_dos_documentos(doc: HtmlElement) -> list[HtmlElement]:
    """A tabela de campos de cada documento, achada pelo rótulo ``Processo``."""
    tabelas: list[HtmlElement] = []
    vistas: set[HtmlElement] = set()
    for label in doc.iter("label"):
        if element_text(label).strip() != "Processo":
            continue
        tabela = find_parent(label, "table")
        if tabela is not None and tabela not in vistas:
            vistas.add(tabela)
            tabelas.append(tabela)
    return tabelas


# O portal escreve "-" na célula do campo sem valor (nos samples, ``assunto``,
# ``relator``, ``ementa`` e a ``data_publicacao`` das monocráticas
# eletrônicas), e deixa outras em branco (a ``data_publicacao`` dos acórdãos
# eletrônicos). Em qualquer campo, os dois contam como valor ausente.
_SEM_VALOR = "-"


def _valor_da_linha(row: HtmlElement) -> str | None:
    """Texto da célula de valor, com os espaços colapsados; ``None`` sem célula, em branco ou com o "-" do portal."""
    value_td = row.find(".//td")
    if value_td is None:
        return None
    valor = " ".join(element_text(value_td, " ", strip=True).split())
    return valor if valor and valor != _SEM_VALOR else None


def _parse_result_table(table: HtmlElement) -> dict:
    """Parse a single result table with alternating label/value rows.

    Célula vazia, ou com o "-" do portal, sai ``None``. O campo do rótulo
    fica no dicionário mesmo assim: a coluna existe sempre que o bloco traz o
    rótulo, como a ``data_publicacao`` dos acórdãos eletrônicos, que vem
    sempre em branco.
    """
    result = {}
    rows = list(table.iter("tr"))
    i = 0
    while i < len(rows):
        label_el = rows[i].find(".//label")
        field_name = FIELD_MAP.get(element_text(label_el, strip=True)) if label_el is not None else None
        if field_name and i + 1 < len(rows):
            valor = _valor_da_linha(rows[i + 1])
            if valor is not None or field_name not in result:  # o rótulo repetido em branco não apaga o valor
                result[field_name] = valor
            i += 2
            continue
        i += 1
    return result


# Ordem das colunas. Com resultados, as colunas saem dos rótulos de cada bloco:
# as monocráticas trazem ``decisao`` em vez de ``orgao_julgador``,
# ``data_julgamento`` e ``acordao``.
_ORDEM = [
    "processo", "classe", "assunto", "relator", "orgao_julgador", "data_julgamento",
    "data_publicacao", "ementa", "acordao", "decisao", "meio_tramitacao", "url_inteiro_teor",
]
_SO_MONOCRATICAS = {"decisao"}
_SO_ACORDAOS = {"orgao_julgador", "data_julgamento", "acordao"}

# Colunas da busca sem resultado, pelo ``tipo_decisao`` pedido, que a página
# vazia não diz: as da busca com resultados do mesmo tipo; em ``todos``, as dos dois.
_COLUNAS_BUSCA_VAZIA: dict[TipoDecisao, list[str]] = {
    "acordaos": [coluna for coluna in _ORDEM if coluna not in _SO_MONOCRATICAS],
    "monocraticas": [coluna for coluna in _ORDEM if coluna not in _SO_ACORDAOS],
    "todos": _ORDEM,
}


def arvore_da_pagina(html: str) -> HtmlElement:
    """Uma página de resultados, HTML da lista ou XML da paginação, lida como HTML."""
    return parse_html(html)


def documentos_da_pagina(html: str, soup: HtmlElement | None = None) -> list[tuple[str, dict]]:
    """As decisões de uma página de resultados (HTML ou XML da paginação), com o índice de cada uma na tabela.

    A página é lida uma vez. Os campos e o link do inteiro teor de cada decisão
    saem das células com o índice dela no id (:data:`CELULA_DO_DOCUMENTO`),
    sem parear por posição: o documento sem o link não passa o seguinte para ele.

    Args:
        html: A página.
        soup: A página já lida (:func:`arvore_da_pagina`), para não lê-la de novo.

    Raises:
        BuscaRecusadaError: A página é o formulário com a mensagem de
            validação do portal (:func:`mensagens_de_validacao`).
        PaginaInesperadaError: Um bloco de campos fica fora das células da
            tabela da lista, como no formulário de busca, que traz o rótulo
            ``Processo``.
    """
    doc = arvore_da_pagina(html) if soup is None else soup
    if mensagem := recusa_da_busca(html, doc):
        raise BuscaRecusadaError(mensagem, tribunal="TJPE", etapa="cjsg")

    urls = _urls_do_inteiro_teor(doc)
    documentos: list[tuple[str, dict]] = []
    for tabela in _tabelas_dos_documentos(doc):
        if (indice := _indice_na_tabela(tabela)) is None:
            raise PaginaInesperadaError(
                "TJPE cjsg: a página traz um bloco com o rótulo 'Processo' fora da tabela de resultados "
                "(resultadoDataTable); não é uma página de resultados.",
                tribunal="TJPE",
                etapa="cjsg",
            )
        documento = _parse_result_table(tabela)
        if any(valor is not None for valor in documento.values()):  # o bloco todo em branco não é decisão
            if indice in urls:
                documento["url_inteiro_teor"] = urls[indice]
            documentos.append((indice, documento))
    return documentos


def cjsg_parse(raw_pages: list[str], tipo_decisao: TipoDecisao = "acordaos") -> pd.DataFrame:
    """Parse a list of raw HTML pages from cjsg_download into a DataFrame.

    Each page contains up to 5 result blocks structured as label/value
    table rows.

    As decisões monocráticas não têm o rótulo ``Ementa`` no bloco: saem com
    ``ementa`` ausente (``None``), e a coluna existe mesmo quando nenhuma
    linha da busca tem ementa. O texto delas (rótulo ``Decisão``) sai em
    ``decisao``, que só existe quando alguma linha é monocrática e fica
    ausente nos acórdãos; o rótulo ``Data da Publicação`` (sem "/Fonte") sai
    em ``data_publicacao``. Célula vazia, ou com o "-" que o portal escreve no
    campo sem valor, sai ``None``, e a coluna existe quando algum bloco traz o
    rótulo. O portal não publica a data de
    publicação dos processos eletrônicos (célula em branco nos acórdãos, "-"
    nas monocráticas): ``data_publicacao`` sai ``NaT`` neles, e as
    monocráticas eletrônicas ficam sem data nenhuma.

    A página sem resultado não diz o tipo de decisão pedido: a busca vazia
    traz as colunas da busca com resultados do ``tipo_decisao`` (as dos dois
    tipos em ``"todos"``).

    Raises:
        BuscaRecusadaError: Uma página é o formulário com a mensagem de
            validação do portal (:func:`mensagens_de_validacao`), como no
            download.
        PaginaInesperadaError: Uma página traz um bloco de campos fora da
            tabela de resultados, como o formulário de busca
            (:func:`documentos_da_pagina`).
    """
    documentos = [documento for html in raw_pages for _, documento in documentos_da_pagina(html)]
    return tabela_dos_documentos(documentos, tipo_decisao)


def tabela_dos_documentos(documentos: list[dict], tipo_decisao: TipoDecisao = "acordaos") -> pd.DataFrame:
    """A tabela de :func:`cjsg_parse` a partir das decisões já lidas (:func:`documentos_da_pagina`).

    Para quem já leu as páginas, como o download, que não as lê de novo.
    """
    if not documentos:
        return pd.DataFrame(columns=_COLUNAS_BUSCA_VAZIA[tipo_decisao])
    df = pd.DataFrame(documentos)
    # O texto ausente vira ``None`` no embrulho dos métodos públicos
    # (``core.base``); aqui basta a coluna ``ementa`` existir sempre.
    if "ementa" not in df.columns:
        df["ementa"] = None

    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])

    cols = [c for c in _ORDEM if c in df.columns]
    cols += [c for c in df.columns if c not in _ORDEM]
    df = df[cols]

    return df
