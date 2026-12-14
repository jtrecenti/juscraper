"""Parser da lista resumida da busca de jurisprudência do TRF3.

Cada documento é um ``li.acordao-retorno`` com quatro blocos:

* ``div.processo``: número do processo e botões com links;
* ``div.informacoes-basicas``: ``span.info`` em ordem fixa, que o portal não
  rotula (ver :func:`_informacoes_basicas`);
* ``div.ementa``: a ementa, ou o texto da decisão nas monocráticas;
* ``div.acordao`` (oculto): o inteiro teor.
"""
from __future__ import annotations

import logging
import re

import pandas as pd

from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...core.parse_utils import coerce_br_date_columns
from ...utils.cnj import format_cnj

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

#: Seletor de um documento na lista resumida. O download usa o mesmo seletor
#: para reconhecer uma página como lista, de modo que "página válida" e "página
#: que o parser sabe ler" não se separem.
SELETOR_DOCUMENTO = "li.acordao-retorno"

#: Colunas na ordem do DataFrame; a busca sem resultado também as traz.
COLUNAS_PRINCIPAIS = [
    "processo", "classe", "orgao_julgador", "relator", "relator_acordao",
    "data_julgamento", "data_publicacao", "meio_publicacao", "ementa",
    "base", "url_inteiro_teor", "inteiro_teor",
]


def _texto(tag: HtmlElement | None, sep: str = " ") -> str | None:
    if tag is None:
        return None
    texto = element_text(tag, sep, strip=True)
    return texto or None


def _texto_com_quebras(tag: HtmlElement | None) -> str | None:
    """Texto do bloco com uma quebra de linha por ``<br>``.

    As quebras do código-fonte HTML não contam: só ``<br>`` separa linhas.
    Também não se usa separador em ``get_text``, porque o portal marca o termo
    pesquisado com ``<em>`` no meio da frase e o separador partiria a frase
    ali. Sequências de ``<br>`` viram no máximo uma linha em branco.
    """
    if tag is None:
        return None
    brs = list(tag.iter("br"))
    for br in brs:
        br.text = "\ue000"
    bruto = tag.text_content()
    for br in brs:
        br.text = None
    linhas = [" ".join(parte.split()) for parte in bruto.split("\ue000")]
    texto = re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()
    return texto or None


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
    """Lê os ``span.info`` de ``div.informacoes-basicas``.

    A ordem observada é classe, órgão julgador, relator, relator para o
    acórdão (só quando existe), publicação (``<meio> DATA: dd/mm/aaaa``) e
    data de julgamento (``Julgamento:`` ou, nas monocráticas, ``Decisão:``).
    Os três primeiros vêm sempre, mesmo vazios; por isso são lidos pela
    posição. Publicação e julgamento são reconhecidos pelo rótulo. O relator
    para o acórdão vem num span sem rótulo (a página do documento o chama de
    "Relator(a) para acórdão"); ele é reconhecido por começar com título de
    magistrado (``Desembargador(a)``, ``Juiz(a)``). Span que não case com
    nenhum desses formatos é ignorado, para que texto novo do portal não vire
    relator por exclusão.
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


def _parse_item(item: HtmlElement, base: str | None) -> dict:
    processo = _texto(css_first(item, "div.processo > span.info"))
    integra = css_first(item, "button.btn-integra-acordao[data-link]")
    return {
        "processo": processo,
        **_informacoes_basicas(item),
        "ementa": _texto_com_quebras(css_first(item, "div.ementa")),
        "inteiro_teor": _texto_com_quebras(css_first(item, "div.acordao")),
        "url_inteiro_teor": integra.get("data-link") if integra is not None else None,
        "base": base,
    }


def cjsg_parse_manager(resultados_brutos: list[str]) -> pd.DataFrame:
    """Converte as páginas da lista resumida em um DataFrame, uma linha por documento.

    Args:
        resultados_brutos: HTML de cada página, como devolvido por
            ``cjsg_download_manager``.

    Returns:
        DataFrame com as colunas de :data:`COLUNAS_PRINCIPAIS`, também na busca vazia.
            ``data_julgamento`` e ``data_publicacao`` saem como ``datetime.date``;
            ``processo`` sai no formato CNJ quando tem 20 dígitos.
    """
    registros: list[dict] = []
    for html in resultados_brutos:
        doc = parse_html(html)
        base = _base_da_pagina(doc)
        registros.extend(_parse_item(item, base) for item in css_select(doc, SELETOR_DOCUMENTO))

    df = pd.DataFrame(registros, columns=COLUNAS_PRINCIPAIS)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))
    return df
