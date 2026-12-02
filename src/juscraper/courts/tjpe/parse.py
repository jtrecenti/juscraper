"""Parse raw HTML results from the TJPE jurisprudence search."""

import re
import warnings

import pandas as pd
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from juscraper.core.exceptions import BuscaRecusadaError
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


def mensagens_de_validacao(html: str | Tag) -> str | None:
    """As mensagens de validação do JSF que o formulário traz de volta; ``None`` sem elas.

    Com um campo que o portal não aceita, o POST devolve o formulário com a
    mensagem em ``span.rich-messages-label``, como em
    ``formPesquisaJurisprudencia:selectRelator: Erro de validação: informação
    inválida.`` (relator fora do dropdown, 01/12/2026).
    """
    soup = html if isinstance(html, Tag) else BeautifulSoup(html, "html.parser")
    rotulos = soup.select("span.rich-messages-label")
    textos = [rotulo.get_text(" ", strip=True) for rotulo in rotulos]
    return " ".join(texto for texto in textos if texto) or None


def recusa_da_busca(html: str, soup: Tag | None = None) -> str | None:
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


def _extract_inteiro_teor_urls(soup: BeautifulSoup) -> dict[int, str]:
    """Extract 'Íntegra do Acórdão' URLs indexed by result position."""
    urls = {}
    base = "https://www.tjpe.jus.br"
    for i, link in enumerate(soup.find_all("a", href=re.compile(r"downloadInteiroTeor"))):
        href = str(link["href"])
        if href.startswith("/"):
            href = base + href
        urls[i] = href
    return urls


def _find_result_tables(soup: BeautifulSoup) -> list:
    """Find all result data tables by locating 'Processo' labels."""
    tables = []
    for label in soup.find_all("label", string=lambda t: t and t.strip() == "Processo"):
        table = label.find_parent("table")
        if table and table not in tables:
            tables.append(table)
    return tables


def _valor_da_linha(row: Tag) -> str:
    """Texto da célula de valor, com os espaços colapsados (``""`` sem célula)."""
    value_td = row.find("td")
    if not value_td:
        return ""
    return " ".join(value_td.get_text(separator=" ", strip=True).split())


def _parse_result_table(table: Tag) -> dict:
    """Parse a single result table with alternating label/value rows.

    Célula vazia conta como rótulo ausente: o campo fica de fora e sai ``None``.
    """
    result = {}
    rows = table.find_all("tr")
    i = 0
    while i < len(rows):
        label_el = rows[i].find("label")
        field_name = FIELD_MAP.get(label_el.get_text(strip=True)) if label_el else None
        if field_name and i + 1 < len(rows):
            value = _valor_da_linha(rows[i + 1])
            if value:
                result[field_name] = value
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


def arvore_da_pagina(html: str) -> BeautifulSoup:
    """Uma página de resultados, HTML da lista ou XML da paginação, lida como HTML."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
        return BeautifulSoup(html, "html.parser")


def linhas_da_pagina(html: str) -> list[dict]:
    """As decisões de uma página de resultados (HTML ou XML da paginação)."""
    soup = arvore_da_pagina(html)
    if mensagem := recusa_da_busca(html, soup):
        raise BuscaRecusadaError(mensagem, tribunal="TJPE", etapa="cjsg")

    inteiro_teor_urls = _extract_inteiro_teor_urls(soup)
    linhas = []
    for idx, table in enumerate(_find_result_tables(soup)):
        result = _parse_result_table(table)
        if result:
            if idx in inteiro_teor_urls:
                result["url_inteiro_teor"] = inteiro_teor_urls[idx]
            linhas.append(result)
    return linhas


def cjsg_parse(raw_pages: list[str], tipo_decisao: TipoDecisao = "acordaos") -> pd.DataFrame:
    """Parse a list of raw HTML pages from cjsg_download into a DataFrame.

    Each page contains up to 5 result blocks structured as label/value
    table rows.

    As decisões monocráticas não têm o rótulo ``Ementa`` no bloco: saem com
    ``ementa`` ausente (``None``), e a coluna existe mesmo quando nenhuma
    linha da busca tem ementa. O texto delas (rótulo ``Decisão``) sai em
    ``decisao``, que só existe quando alguma linha é monocrática e fica
    ausente nos acórdãos; o rótulo ``Data da Publicação`` (sem "/Fonte") sai
    em ``data_publicacao``. Célula vazia conta como rótulo ausente.

    A página sem resultado não diz o tipo de decisão pedido: a busca vazia
    traz as colunas da busca com resultados do ``tipo_decisao`` (as dos dois
    tipos em ``"todos"``).

    Raises:
        BuscaRecusadaError: Uma página é o formulário com a mensagem de
            validação do portal (:func:`mensagens_de_validacao`), como no
            download.
    """
    all_results = [linha for html in raw_pages for linha in linhas_da_pagina(html)]
    if not all_results:
        return pd.DataFrame(columns=_COLUNAS_BUSCA_VAZIA[tipo_decisao])
    df = pd.DataFrame(all_results)
    # O texto ausente vira ``None`` no embrulho dos métodos públicos
    # (``core.base``); aqui basta a coluna ``ementa`` existir sempre.
    if "ementa" not in df.columns:
        df["ementa"] = None

    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])

    cols = [c for c in _ORDEM if c in df.columns]
    cols += [c for c in df.columns if c not in _ORDEM]
    df = df[cols]

    return df
