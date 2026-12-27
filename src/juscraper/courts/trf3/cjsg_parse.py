"""Parser da lista resumida da busca de jurisprudência do TRF3.

Cada documento é um ``li.acordao-retorno`` com o processo (``div.processo``),
os ``span.info`` sem rótulo de ``div.informacoes-basicas``, a ementa ou decisão
(``div.ementa``) e um bloco oculto (``div.acordao``) com o inteiro teor ou,
nos acórdãos antigos, só o resultado do julgamento.
"""
from __future__ import annotations

import logging
import re

from juscraper.common.sob_demanda import pd

from ...common.cnj import format_cnj
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...core.tabelas import coerce_br_date_columns
from ...schemas.cjsg import Instancia, TipoDaDecisao
from .cjsg_schemas import BASE_DA_INSTANCIA

logger = logging.getLogger("juscraper.trf3.cjsg")

_PUBLICACAO_RE = re.compile(r"^(?P<meio>.*?)\s*DATA:\s*(?P<data>\d{2}/\d{2}/\d{4})", re.IGNORECASE)
_DECISAO_RE = re.compile(r"^(?:Julgamento|Decis[ãa]o)\s*:\s*(?P<data>\d{2}/\d{2}/\d{4})", re.IGNORECASE)
# Título de magistrado no começo do span: "Desembargadora Federal ...",
# "JUIZ CONVOCADO ...", "Juíza Federal ...". O portal não rotula o relator
# para o acórdão; o que o identifica é ser um nome de magistrado.
_MAGISTRADO_RE = re.compile(r"^(?:desembargador|ju[ií]z)a?\b", re.IGNORECASE)

# Título da página de resultados -> base. As monocráticas do TRF3 e das Turmas
# Recursais têm o mesmo título; separa-as o critério "Base: Recursais".
_TITULO_BASE = {
    "base trf3": "acordaos",
    "base recursais": "turmas_recursais",
    "base monocráticas": "monocraticas",
}

_INSTANCIA_DA_BASE: dict[str | None, Instancia] = {
    base: instancia for bases in BASE_DA_INSTANCIA.values() for instancia, base in bases.items()
}

_TIPO_DA_BASE: dict[str | None, TipoDaDecisao] = {
    "acordaos": "acordao", "turmas_recursais": "acordao",
    "monocraticas": "monocratica", "monocraticas_turmas_recursais": "monocratica",
}

#: Seletor de um documento na lista; o download o usa para reconhecer a lista.
SELETOR_DOCUMENTO = "li.acordao-retorno"

#: Colunas na ordem do DataFrame; a busca sem resultado também as traz.
COLUNAS_PRINCIPAIS = [
    "processo", "classe", "orgao_julgador", "relator", "relator_acordao",
    "data_julgamento", "data_publicacao", "meio_publicacao", "ementa", "decisao",
    "base", "instancia", "tipo_decisao", "url_inteiro_teor", "inteiro_teor",
]


def _texto(tag: HtmlElement | None, sep: str = " ") -> str | None:
    return element_text(tag, sep, strip=True) or None


def _juntar_linhas(bruto: str) -> str | None:
    r"""Normaliza espaços de cada linha separada por ``\ue000`` e limita a uma linha em branco seguida."""
    linhas: list[str] = []
    for parte in bruto.split("\ue000"):
        if parte and not parte.isspace():
            linhas.append(" ".join(parte.split()))
        elif linhas and linhas[-1]:
            linhas.append("")
    if linhas and not linhas[-1]:
        linhas.pop()
    return "\n".join(linhas) or None


def _texto_com_quebras(tag: HtmlElement | None) -> str | None:
    """Texto do bloco com uma quebra por ``<br>`` e no máximo uma linha em branco seguida.

    Sem separador no texto, porque o portal marca o termo pesquisado com ``<em>`` no meio da frase.
    """
    if tag is None:
        return None
    brs = list(tag.iter("br"))
    if not brs:
        return " ".join(tag.text_content().split()) or None
    for br in brs:
        br.text = "\ue000"
    bruto = tag.text_content()
    for br in brs:
        br.text = None
    return _juntar_linhas(bruto)


def _base_da_pagina(doc: HtmlElement) -> str | None:
    """Identifica a base pelo título e pelo critério que o portal ecoa."""
    titulo = (_texto(css_first(doc, ".texto-titulo")) or "").lower()
    base = next((valor for chave, valor in _TITULO_BASE.items() if chave in titulo), None)
    if base == "monocraticas":
        criterio = (_texto(css_first(doc, ".texto-subtitulo")) or "").lower()
        if re.search(r"base:\s*recursais", criterio):
            base = "monocraticas_turmas_recursais"
    return base


def _informacoes_basicas(item: HtmlElement) -> dict[str, str | None]:
    """Lê os ``span.info`` de ``div.informacoes-basicas``, que o portal não rotula.

    Classe, órgão julgador e relator vêm sempre e são lidos pela posição. Os
    demais se reconhecem pelo conteúdo: relator para o acórdão (título de
    magistrado), publicação (``<meio> DATA: dd/mm/aaaa``) e julgamento
    (``Julgamento:`` ou ``Decisão:``). Span desconhecido é ignorado.
    """
    spans = [element_text(s, " ", strip=True) for s in css_select(item, "div.informacoes-basicas > span.info")]
    info: dict[str, str | None] = {
        "classe": spans[0] if len(spans) > 0 else None,
        "orgao_julgador": spans[1] if len(spans) > 1 else None,
        "relator": spans[2] if len(spans) > 2 else None,
        "relator_acordao": None,
        "data_publicacao": None,
        "meio_publicacao": None,
        "data_julgamento": None,
    }
    relatores_acordao: list[str] = []
    for span in spans[3:]:
        if decisao := _DECISAO_RE.match(span):
            info["data_julgamento"] = decisao.group("data")
        elif publicacao := _PUBLICACAO_RE.match(span):
            info["data_publicacao"] = publicacao.group("data")
            info["meio_publicacao"] = publicacao.group("meio").strip() or None
        elif _MAGISTRADO_RE.match(span):
            relatores_acordao.append(span)
        elif span:
            logger.debug("TRF3 cjsg: span de informações básicas não reconhecido: %r", span)
    if relatores_acordao:
        info["relator_acordao"] = "; ".join(relatores_acordao)
    return {chave: (valor or None) for chave, valor in info.items()}


def _decisao_e_inteiro_teor(texto: str | None, processo: str | None, base: str | None) -> tuple[str | None, str | None]:
    """Separa o resultado do julgamento do acórdão inteiro, que o portal põe no mesmo bloco.

    Nos acórdãos que não vieram do PJe, o bloco costuma ter só o resultado
    ("decide a Egrégia Terceira Turma..."). O acórdão inteiro traz o número do
    processo no cabeçalho, e o resultado não: a regra separou os 6.850
    acórdãos lidos em 24/12/2026 (#1344). Vale só para a base de acórdãos do
    TRF3, a que foi medida.
    """
    if texto is None or processo is None or base != "acordaos" or processo in texto:
        return None, texto
    return texto, None


def _parse_item(item: HtmlElement, base: str | None) -> dict:
    processo = format_cnj(_texto(css_first(item, "div.processo > span.info")), strict=False)
    decisao, inteiro_teor = _decisao_e_inteiro_teor(_texto_com_quebras(css_first(item, "div.acordao")), processo, base)
    integra = css_first(item, "button.btn-integra-acordao[data-link]")
    return {
        "processo": processo,
        **_informacoes_basicas(item),
        "ementa": _texto_com_quebras(css_first(item, "div.ementa")),
        "decisao": decisao,
        "inteiro_teor": inteiro_teor,
        "url_inteiro_teor": integra.get("data-link") if integra is not None else None,
        "base": base,
        "instancia": _INSTANCIA_DA_BASE.get(base),
        "tipo_decisao": _TIPO_DA_BASE.get(base),
    }


def cjsg_parse_manager(resultados_brutos: list[str]) -> pd.DataFrame:
    """Converte as páginas da lista resumida em um DataFrame, uma linha por documento.

    Args:
        resultados_brutos: HTML de cada página da lista.

    Returns:
        DataFrame com as colunas de :data:`COLUNAS_PRINCIPAIS`, também na busca vazia.
    """
    registros: list[dict] = []
    for html in resultados_brutos:
        doc = parse_html(html)
        base = _base_da_pagina(doc)
        registros.extend(_parse_item(item, base) for item in css_select(doc, SELETOR_DOCUMENTO))

    df = pd.DataFrame(registros, columns=COLUNAS_PRINCIPAIS)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    return df
