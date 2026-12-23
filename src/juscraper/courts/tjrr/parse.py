"""Lê o HTML da pesquisa de jurisprudência do TJRR."""
import re

import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.cnj import format_cnj
from juscraper.common.texto import normalizar_texto
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html
from juscraper.core.tabelas import coerce_br_date_columns

# A página de resultados tem duas tabelas: ``dataTablePesquisa`` (acórdãos) e
# ``dataTablePesquisa2`` (decisões monocráticas). Nas páginas 2+ o download
# junta só as linhas (``<tr>``) das duas, sem a tabela em volta; por isso a
# origem é lida da própria linha, no id dos botões dela
# (``formPesquisa:j_idtNNN:dataTablePesquisa2:10:j_idt222``), presentes em
# toda linha dos samples. O download também usa os dois nomes.
_ACORDAOS = "dataTablePesquisa"
_MONOCRATICAS = "dataTablePesquisa2"
_TIPO_POR_TABELA = {_ACORDAOS: "acordao", _MONOCRATICAS: "monocratica"}
_TABELA_NO_ID_RE = re.compile(rf":({_MONOCRATICAS}|{_ACORDAOS}):")


def _tipo_decisao(div: HtmlElement) -> str | None:
    """Diz se a linha veio da tabela de acórdãos ou da de monocráticas."""
    for tag in css_select(div, "[id]"):
        match = _TABELA_NO_ID_RE.search(tag.get("id") or "")
        if match:
            return _TIPO_POR_TABELA[match.group(1)]
    return None


# Trecho do título do campo (em maiúsculas) e a coluna dele. Vale o primeiro
# trecho, nesta ordem, que aparece no título: "ÓRGÃO JULGADOR" é
# ``orgao_julgador``, e "DATA DO JULGAMENTO", ``data_julgamento``.
_COLUNA_POR_TITULO = {
    "RELATOR": "relator",
    "JULGADOR": "orgao_julgador",
    "JULGAMENTO": "data_julgamento",
    "PUBLICA": "data_publicacao",
    "EMENTA": "ementa",
}


def _processo_e_classe(text_div: HtmlElement) -> dict:
    """O número do processo (CNJ) e a classe, lidos das linhas do campo ``PROCESSO``."""
    campos = {}
    for linha in element_text(text_div, "\n").strip().split("\n"):
        line = linha.strip()
        if re.match(r"^\d{20}$", line):
            campos["processo"] = format_cnj(line, strict=False)
        elif re.match(r"^[A-Z]", line) and "Segredo" not in line:
            campos["classe"] = line.strip()
    return campos


def _coluna_do_titulo(titulo: str) -> str | None:
    """A coluna do campo pelo título em maiúsculas (ver ``_COLUNA_POR_TITULO``), ou ``None`` se nenhuma casa."""
    return next((coluna for trecho, coluna in _COLUNA_POR_TITULO.items() if trecho in titulo), None)


def _parse_result_div(div: HtmlElement) -> dict:
    """Os campos de um resultado da página."""
    result = {}
    for field in css_select(div, "div.docParagrafo"):
        title_div = css_first(field, "div.docTitulo")
        text_div = css_first(field, "div.docTexto")
        if title_div is None or text_div is None:
            continue
        title = element_text(title_div, strip=True).rstrip(":").upper()
        if "PROCESSO" in title:
            result.update(_processo_e_classe(text_div))
            continue
        coluna = _coluna_do_titulo(title)
        if coluna is None:
            continue
        text = element_text(text_div, strip=True)
        result[coluna] = normalizar_texto(text) if coluna == "ementa" else text

    return result


# Colunas principais, na ordem do DataFrame, e as da busca sem resultado. Com
# resultados, as colunas saem dos rótulos que cada decisão traz.
_COLUNAS = [
    "processo", "classe", "relator", "orgao_julgador", "data_julgamento",
    "data_publicacao", "ementa", "tipo_decisao",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das páginas HTML.

    ``tipo_decisao`` sai ``None``, com ``UserWarning``, quando a linha não diz
    a tabela de origem.

    Args:
        resultados_brutos: Páginas HTML, uma string por página.
    """
    registros = []
    for html in resultados_brutos:
        doc = parse_html(html)
        for div in css_select(doc, 'div[id^="resultados"]'):
            registro = _parse_result_div(div)
            if registro:
                registro["tipo_decisao"] = _tipo_decisao(div)
                registros.append(registro)

    if not registros:
        return pd.DataFrame(columns=_COLUNAS)
    df = pd.DataFrame(registros)

    sem_tipo = int(df["tipo_decisao"].isna().sum())
    if sem_tipo:
        avisar(
            f"TJRR: {sem_tipo} de {len(df)} linha(s) sem tipo_decisao: a linha não "
            "indica se veio da tabela de acórdãos ou da de decisões monocráticas."
        )

    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])

    cols_principais = [c for c in _COLUNAS if c in df.columns]
    cols_restantes = [c for c in df.columns if c not in _COLUNAS]
    df = df[cols_principais + cols_restantes]
    return df
