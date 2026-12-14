"""HTML parser for TRF PJe ``ConsultaPublica`` detail pages (TRF5, TJPE).

PJe renders the detail page as XHTML with stable ID suffixes
(``processoEvento``, ``processoPartesPoloAtivoResumidoList``, etc.) and
labeled ``<div class="propertyView">`` panels. This parser walks the
labels by visible text and the tables by ID suffix, so deployment-specific
``j_idNNN`` prefixes don't matter. The same parser serves all the PJe
ConsultaPública JSF deployments; the only known markup difference (number of
``<td>`` cells in the polo tables) is absorbed defensively (see
:func:`_parse_polo`).
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html

_PROCESS_LABELS = {
    # Visible label -> output key. Labels carry HTML entities in raw bytes
    # (``N&uacute;mero``); BS4 decodes them when ``get_text`` runs.
    "Número Processo": "processo",
    "Data da Distribuição": "data_distribuicao",
    "Classe Judicial": "classe",
    "Assunto": "assunto",
    "Jurisdição": "jurisdicao",
    "Órgão Julgador": "orgao_julgador",
    "Endereço": "endereco_orgao",
}


def _norm_ws(text: str | None) -> str | None:
    if text is None:
        return None
    s = re.sub(r"\s+", " ", text).strip()
    return s or None


def _iterar_textos_em_negrito(el: HtmlElement) -> Iterator[tuple[bool, str]]:
    """Percorre os nós de texto de ``el`` dizendo se o pai direto é ``<b>``."""
    em_negrito = el.tag == "b"
    if el.text:
        yield em_negrito, el.text
    for filho in el:
        yield from _iterar_textos_em_negrito(filho)
        if filho.tail:
            yield em_negrito, filho.tail


def _pares_em_negrito(value_el: HtmlElement) -> Iterator[tuple[str | None, str | None]]:
    """Pares ``rótulo -> valor`` de um painel sem rótulo que os traz em negrito.

    O painel do órgão julgador tem o ``<label>`` vazio e o conteúdo
    ``<b>Órgão Julgador</b><br/>valor<div><b>Endereço</b><br/>valor</div>``.
    O valor de cada ``<b>`` é o texto que vem depois dele, até o próximo
    ``<b>`` ou o fim do painel.
    """
    rotulo: str | None = None
    textos: list[str] = []
    for em_negrito, texto in _iterar_textos_em_negrito(value_el):
        if em_negrito:
            if rotulo is not None:
                yield rotulo, _norm_ws(" ".join(textos))
            rotulo, textos = _norm_ws(texto), []
        elif rotulo is not None:
            textos.append(texto)
    if rotulo is not None:
        yield rotulo, _norm_ws(" ".join(textos))


def _parse_property_views(doc: HtmlElement) -> dict[str, str | None]:
    """Pull ``label -> value`` pairs out of the top ``propertyView`` panels."""
    out: dict[str, str | None] = dict.fromkeys(_PROCESS_LABELS.values())
    for div in css_select(doc, "div.propertyView"):
        label_el = css_first(div, ".name")
        value_el = css_first(div, ".value")
        if label_el is None or value_el is None:
            continue
        label = _norm_ws(element_text(label_el))
        pares = [(label, _norm_ws(element_text(value_el, " ")))] if label else _pares_em_negrito(value_el)
        for rotulo, valor in pares:
            key = _chave_do_rotulo(rotulo)
            if key:
                out[key] = valor
    return out


def _chave_do_rotulo(rotulo: str | None) -> str | None:
    """Coluna de saída do rótulo visível, ou ``None`` se o rótulo não interessa."""
    if not rotulo:
        return None
    return next((key for visible, key in _PROCESS_LABELS.items() if rotulo.startswith(visible)), None)


def _tabela_por_sufixo(doc: HtmlElement, suffix: str) -> HtmlElement | None:
    sufixo = f":{suffix}"
    return next((t for t in doc.iter("table") if (t.get("id") or "").endswith(sufixo)), None)


def _parse_polo(doc: HtmlElement, suffix: str) -> list[dict[str, str | None]]:
    """Parse a polo (ativo/passivo) participants table into a list of dicts.

    TRF1 renders 3 ``<td>`` cells per row (an empty leading cell, then
    participant text and status); TRF5 renders 2 (participant text, then
    status). Reading the *last two* non-empty cells handles both shapes and
    stays forward-compatible if a leading cell is added or dropped.
    """
    table = _tabela_por_sufixo(doc, suffix)
    if table is None:
        return []
    out: list[dict[str, str | None]] = []
    for tr in table.iter("tr"):
        cells = list(tr.iter("td"))
        if len(cells) < 2:
            continue
        participante = _norm_ws(element_text(cells[-2], " "))
        situacao = _norm_ws(element_text(cells[-1], " "))
        if participante:
            out.append({"participante": participante, "situacao": situacao})
    return out


_MOV_RE = re.compile(
    r"^\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})\s*-\s*(.+?)\s*$",
    flags=re.DOTALL,
)


def _parse_movimentacoes(doc: HtmlElement) -> list[dict[str, str | None]]:
    """Parse the movimentações table into ``[{data, descricao, documento}, ...]``.

    Each row's first cell carries the timestamped movement; the second carries
    a related document descriptor when there is one (most rows leave it empty).
    """
    table = _tabela_por_sufixo(doc, "processoEvento")
    if table is None:
        return []
    out: list[dict[str, str | None]] = []
    for tr in table.iter("tr"):
        cells = list(tr.iter("td"))
        if not cells:
            continue
        mov_text = _norm_ws(element_text(cells[0], " "))
        if not mov_text:
            continue
        m = _MOV_RE.match(mov_text)
        if m:
            data, descricao = m.group(1), _norm_ws(m.group(2))
        else:
            data, descricao = None, mov_text
        documento = (
            _norm_ws(element_text(cells[1], " ")) if len(cells) > 1 else None
        )
        out.append({"data": data, "descricao": descricao, "documento": documento})
    return out


# A data é ISO (``yyyy-MM-dd``) com hora opcional; ancorá-la no formato evita
# que o ``-`` interno da data seja lido como o separador dos campos.
_DOC_RE = re.compile(
    r"ID:\s*(\d+)\s*-\s*(\d{4}-\d{2}-\d{2}(?:\s+[\d:.]+)?)\s*-\s*(.+?)$",
    flags=re.DOTALL,
)


def _parse_documentos(doc: HtmlElement) -> list[dict[str, str | None]]:
    """Lê a tabela de documentos como ``[{id, data, descricao}, ...]``.

    O PJe escreve cada linha como
    ``ID: <id> - <yyyy-MM-dd HH:MM:SS.fff> - <descricao>``. A linha fora desse
    formato guarda o texto inteiro em ``descricao``, para não perder dado
    quando o formato muda. As páginas do TRF1 e do TRF5 dos samples listam os
    documentos sem o prefixo ``ID:`` e caem nesse caso.
    """
    table = _tabela_por_sufixo(doc, "processoDocumentoGridTab")
    if table is None:
        return []
    out: list[dict[str, str | None]] = []
    for tr in table.iter("tr"):
        cells = list(tr.iter("td"))
        if not cells:
            continue
        text = _norm_ws(element_text(cells[0], " ")) or ""
        # Strip the "Visualizar documentos" link prefix when present.
        text = re.sub(r"^Visualizar documentos\s*", "", text, flags=re.IGNORECASE)
        text = text.strip(" |")
        if not text:
            continue
        m = _DOC_RE.search(text)
        if m:
            out.append(
                {
                    "id": m.group(1),
                    "data": _norm_ws(m.group(2)),
                    "descricao": _norm_ws(m.group(3)),
                }
            )
        else:
            out.append({"id": None, "data": None, "descricao": text})
    return out


COLUNAS_DETALHE: tuple[str, ...] = (
    *_PROCESS_LABELS.values(),
    "polo_ativo",
    "polo_passivo",
    "movimentacoes",
    "documentos",
)
"""Colunas de :func:`parse_detail`, na ordem do registro.

O DataFrame do ``cpopg`` as traz mesmo quando nenhum CNJ do lote foi lido,
em vez de sair só com ``id_cnj`` e ``motivo_falha``.
"""


def parse_detail(html: str) -> dict[str, Any]:
    """Parse a TRF PJe detail page into a flat record.

    Returns a dict with the canonical scalar columns
    (``processo``, ``data_distribuicao``, ``classe``, ``assunto``,
    ``jurisdicao``, ``orgao_julgador``, ``endereco_orgao``) plus four
    list-typed columns (``polo_ativo``, ``polo_passivo``, ``movimentacoes``,
    ``documentos``). Missing sections come back as empty lists / ``None``
    rather than raising — sigilo or partially-rendered pages still yield
    a row.
    """
    doc = parse_html(html)
    record: dict[str, Any] = _parse_property_views(doc)
    record["polo_ativo"] = _parse_polo(doc, "processoPartesPoloAtivoResumidoList")
    record["polo_passivo"] = _parse_polo(doc, "processoPartesPoloPassivoResumidoList")
    record["movimentacoes"] = _parse_movimentacoes(doc)
    record["documentos"] = _parse_documentos(doc)
    return record
