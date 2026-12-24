"""Lê o HTML da pesquisa de jurisprudência do TJRR."""
import json
import re

import lxml.html
import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.cnj import format_cnj
from juscraper.common.texto import html_para_texto, normalizar_texto
from juscraper.core.failures import COLUNA_MOTIVO_FALHA, avisar_falhas, falhas_de_processos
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
_LINHA_NO_ID_RE = re.compile(rf":({_MONOCRATICAS}|{_ACORDAOS}):(\d+):")


def linha_da_tabela(div: HtmlElement) -> tuple[str, str] | None:
    """A tabela de origem do resultado e o índice absoluto da linha nela, lidos do id dos botões."""
    for tag in css_select(div, "[id]"):
        match = _LINHA_NO_ID_RE.search(tag.get("id") or "")
        if match:
            return match.group(1), match.group(2)
    return None


# Com ``diretorio``, o download baixa o PDF de cada monocrática na sessão da
# busca e acrescenta à página este ``script``, com o caminho e o motivo de
# falha de cada uma pelo índice da linha (:func:`linha_da_tabela`). Assim a
# página continua uma string, e a retomada grava a tabela já com os caminhos.
ID_DOS_PDFS = "juscraper-pdfs"
COLUNA_CAMINHO_INTEIRO_TEOR = "caminho_inteiro_teor"
# Lido no texto, e não no HTML montado: depois do ``</html>`` da página 1, o
# parser de HTML descarta o ``script``. O JSON escreve ``</`` como ``<\/``.
_PDFS_RE = re.compile(rf'<script type="application/json" id="{ID_DOS_PDFS}">(.*?)</script>', re.DOTALL)


def _pdfs_da_pagina(html: str) -> dict[str, dict] | None:
    """O que o download anotou dos PDFs das monocráticas da página; ``None`` sem ``diretorio``."""
    anotados = _PDFS_RE.search(html)
    return None if anotados is None else json.loads(anotados.group(1))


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


def _ementa(text_div: HtmlElement) -> str:
    """A ementa sem cortar cada pedaço do texto, como faria ``strip=True``.

    O portal marca os termos da busca com ``<mark>``, e ``SIMPLES.
    <mark>DANO</mark> <mark>MORAL</mark> NÃO`` saía ``SIMPLES.DANOMORALNÃO``.
    """
    return normalizar_texto(element_text(text_div)).strip()


# O acordeão "INTEIRO TEOR" do acórdão traz o texto inteiro numa ``div`` oculta,
# ao lado do ``iframe`` do PDF, até a assinatura do relator. O da monocrática só
# traz o ``iframe``, que o navegador preenche com o PDF por AJAX (#1326), e o
# processo em segredo de justiça vem sem o acordeão.
_INTEIRO_TEOR_CSS = 'div.ui-accordion-content div[style^="display:none"]'


def _inteiro_teor(div: HtmlElement) -> str | None:
    """O inteiro teor do acórdão, com um parágrafo por linha; ``None`` sem a ``div`` oculta.

    De 2015 a 2025, o texto separa as linhas com ``<br>``, que viram quebras;
    em parte dos de 2026, e nos mais antigos, só com espaços, e ele sai numa
    linha só.
    """
    oculta = css_first(div, _INTEIRO_TEOR_CSS)
    if oculta is None:
        return None
    # Serializada inteira, e não por ``inner_html``, que devolve o texto do nó
    # sem escapar: o ``&lt;`` do portal viraria uma tag para o ``html_para_texto``.
    return html_para_texto(lxml.html.tostring(oculta, encoding="unicode", with_tail=False)) or None


def _parse_result_div(div: HtmlElement) -> dict:
    """Os campos de um resultado da página; vazio se ele não traz nenhum campo conhecido."""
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
        result[coluna] = _ementa(text_div) if coluna == "ementa" else element_text(text_div, strip=True)

    if result:
        linha = linha_da_tabela(div)
        result["inteiro_teor"] = _inteiro_teor(div)
        result["tipo_decisao"] = None if linha is None else _TIPO_POR_TABELA[linha[0]]
    return result


def _com_o_pdf(registro: dict, div: HtmlElement, pdfs: dict[str, dict]) -> None:
    """Põe em ``registro`` o caminho do PDF e o motivo de falha que o download anotou para a linha."""
    linha = linha_da_tabela(div)
    pdf = pdfs.get(linha[1], {}) if linha is not None and linha[0] == _MONOCRATICAS else {}
    registro[COLUNA_CAMINHO_INTEIRO_TEOR] = pdf.get("caminho")
    registro[COLUNA_MOTIVO_FALHA] = pdf.get("motivo")


def _acordao_sem_texto(div: HtmlElement, registro: dict) -> bool:
    """Acórdão fora de segredo de justiça sem ``inteiro_teor``, que o portal sempre trouxe."""
    return (
        registro["tipo_decisao"] == "acordao"
        and registro["inteiro_teor"] is None
        and css_first(div, "span.segredoJustica") is None
    )


# Colunas principais, na ordem do DataFrame, e as da busca sem resultado. Com
# resultados, as colunas saem dos rótulos que cada decisão traz.
_COLUNAS = [
    "processo", "classe", "relator", "orgao_julgador", "data_julgamento",
    "data_publicacao", "ementa", "inteiro_teor", "tipo_decisao",
]


def _ler_pagina(html: str) -> tuple[list[dict], int]:
    """Os resultados de uma página e quantos são acórdãos fora de segredo de justiça sem ``inteiro_teor``."""
    registros, sem_texto = [], 0
    pdfs = _pdfs_da_pagina(html)
    for div in css_select(parse_html(html), 'div[id^="resultados"]'):
        registro = _parse_result_div(div)
        if registro:
            if pdfs is not None:
                _com_o_pdf(registro, div, pdfs)
            registros.append(registro)
            if _acordao_sem_texto(div, registro):
                sem_texto += 1
    return registros, sem_texto


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das páginas HTML.

    ``tipo_decisao`` sai ``None``, com ``UserWarning``, quando a linha não diz
    a tabela de origem. O acórdão fora de segredo de justiça sem
    ``inteiro_teor`` também avisa: de 2009 a 2026, todos o traziam (#1326), e
    a falta indica que o portal mudou a página.

    Args:
        resultados_brutos: Páginas HTML, uma string por página.
    """
    registros: list[dict] = []
    acordaos_sem_texto = 0
    for html in resultados_brutos:
        da_pagina, sem_texto = _ler_pagina(html)
        registros.extend(da_pagina)
        acordaos_sem_texto += sem_texto

    if not registros:
        return pd.DataFrame(columns=_COLUNAS)
    df = pd.DataFrame(registros)

    sem_tipo = int(df["tipo_decisao"].isna().sum())
    if sem_tipo:
        avisar(
            f"TJRR: {sem_tipo} de {len(df)} linha(s) sem tipo_decisao: a linha não "
            "indica se veio da tabela de acórdãos ou da de decisões monocráticas."
        )
    if acordaos_sem_texto:
        avisar(
            f"TJRR: {acordaos_sem_texto} acórdão(s) fora de segredo de justiça sem inteiro_teor: a "
            "página não traz o texto oculto do acordeão \"INTEIRO TEOR\", que o parser lê."
        )

    if COLUNA_MOTIVO_FALHA in df.columns:
        avisar_falhas(
            falhas_de_processos(df, "processo"),
            "TJRRScraper.cjsg",
            "PDF(s) de decisão monocrática",
            f"As linhas correspondentes saem com {COLUNA_CAMINHO_INTEIRO_TEOR} None.",
        )

    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])

    cols_principais = [c for c in _COLUNAS if c in df.columns]
    cols_restantes = [c for c in df.columns if c not in _COLUNAS]
    df = df[cols_principais + cols_restantes]
    return df
