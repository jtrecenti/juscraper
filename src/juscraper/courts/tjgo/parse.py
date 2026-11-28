"""Parsing helpers for the TJGO jurisprudence search."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import pandas as pd

from juscraper.core.parse_utils import html_para_texto
from juscraper.utils.cnj import CNJ_FORMATADO_RE

# Abertura de cada resultado. No HTML atual do portal a div traz atributos
# (``data-realizador``, ``data-id-arquivo``) depois da classe; o literal
# ``<div class="search-result">`` deixava de casar e o cjsg voltava vazio.
# Os valores podem conter ``>`` (``data-classe-acao='... -> Recursos -> ...'``),
# entao a tag so termina fora das aspas.
_RESULT_OPEN_RE = re.compile(
    r'<div class="search-result"'
    r"""(?:\s+[\w-]+(?:=(?:"[^"]*"|'[^']*'|[^\s>]+))?)*\s*>"""
)
_ID_ARQUIVO_RE = re.compile(
    r"abrirArquivo\('ConsultaJurisprudencia',\s*'(\d+)'\)"
)
# Paragrafo de data: "Publicado em ..." no formato antigo; no HTML atual
# (nov/2026) o mesmo campo vem rotulado "Julgado em ..." (nos samples antigos
# "Publicado em" coincide com o "julgado em" do texto de copia do bloco), e o
# paragrafo do tipo de ato deixou de existir.
_DATA_RE = re.compile(
    r"(?:Publicado|Julgado) em\s*(\d{2}/\d{2}/\d{4}(?:\s*\d{2}:\d{2}:\d{2})?)?"
)


def _parse_date(raw: Any):
    if not raw:
        return None
    raw = raw.strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def has_results(html: str) -> bool:
    """Indica se a pagina traz ao menos um bloco de resultado."""
    return _RESULT_OPEN_RE.search(html) is not None


def n_resultados(html: str) -> int | None:
    """Blocos de resultado da página; ``None`` quando ela não é a página da busca.

    A página da busca, com resultados ou vazia, traz o ``fieldset`` do
    formulário (``id="formLocalizar"``); a busca vazia (ou bloqueada pelo
    Turnstile) conta ``0``.
    """
    if 'id="formLocalizar"' not in html:
        return None
    return len(_RESULT_OPEN_RE.findall(html))


def ids_dos_arquivos(html: str) -> list[str]:
    """O id do arquivo (``abrirArquivo``) de cada resultado da página."""
    return _ID_ARQUIVO_RE.findall(html)


def _split_blocks(html: str) -> list:
    # Cada resultado comeca num <div class="search-result">, e o bloco vai ate o
    # proximo. Os resultados ficam dentro do <fieldset id="formLocalizar">; o
    # ultimo bloco termina no </fieldset>, para nao levar a paginacao, os modais
    # e os scripts do rodape da pagina.
    blocks = _RESULT_OPEN_RE.split(html)[1:]
    if blocks:
        blocks[-1] = blocks[-1].partition("</fieldset>")[0]
    return blocks


def _parse_block(block: str) -> dict:
    proc_match = CNJ_FORMATADO_RE.search(block)
    processo = proc_match.group(0) if proc_match else None

    id_arquivo_match = _ID_ARQUIVO_RE.search(block)
    id_arquivo = id_arquivo_match.group(1) if id_arquivo_match else None

    # The block has a predictable sequence of <p> blocks:
    # <p><b>serventia</b></p>
    # <p><b><i>relator</i></b></p>
    # <p><b>tipo</b></p>
    # <p><b><i>Publicado em ...</i></b></p>
    # <p class="conteudoTexto">texto</p>
    # No HTML atual nao ha o <p> do tipo e a data vem como "Julgado em ...".
    # Depois do texto vem o bloco de trechos do INTEIRO TEOR, que nao entra:
    # sem o <p> do tipo, o primeiro desses paragrafos cairia em ``tipo_ato``.
    paragraphs = re.findall(r"<p([^>]*)>(.*?)</p>", block, re.DOTALL)
    serventia: str | None = None
    relator: str | None = None
    tipo: str | None = None
    data_raw: str | None = None
    texto: str | None = None
    for attrs, content in paragraphs:
        if "conteudoTexto" in attrs:
            texto = html_para_texto(content)
            break
        # Campo curto, numa linha só. O clean_html poria espaço no lugar das tags
        # inline (``<b>foo</b>,`` -> ``"foo ,"``).
        cleaned = (html_para_texto(content) or "").replace("\n", " ")
        if not cleaned:
            continue
        data_match = _DATA_RE.match(cleaned)
        if data_match:
            data_raw = data_match.group(1)
            continue
        if serventia is None:
            serventia = cleaned
        elif relator is None:
            relator = cleaned
        elif tipo is None:
            tipo = cleaned

    return {
        "processo": processo,
        "id_arquivo": id_arquivo,
        "serventia": serventia,
        "relator": relator,
        "tipo_ato": tipo,
        "data_publicacao": _parse_date(data_raw),
        "texto": texto,
    }


# Colunas do DataFrame (os campos de ``OutputCJSGTJGO``), para a busca sem
# resultado tambem as trazer.
_COLUNAS = list(_parse_block(""))


def cjsg_parse(raw_pages: list) -> pd.DataFrame:
    """Transform raw HTML pages into a tidy DataFrame."""
    rows: list = []
    for html in raw_pages:
        if not html:
            continue
        rows.extend(_parse_block(block) for block in _split_blocks(html))
    return pd.DataFrame(rows, columns=_COLUNAS)
