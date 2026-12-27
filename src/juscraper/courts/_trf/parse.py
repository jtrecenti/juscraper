"""Parser do detalhe da consulta pública do PJe (TRF5, TJPE).

Lê os painéis ``propertyView`` pelo rótulo visível e as tabelas pelo sufixo do
id, então os prefixos ``j_idNNN`` de cada implantação não importam.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

from juscraper.common.datas import ler_data_e_hora_br, ler_data_e_hora_iso
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html

_PROCESS_LABELS = {
    # Visible label -> output key. Labels carry HTML entities in raw bytes
    # (``N&uacute;mero``); lxml decodes them while parsing.
    "Número Processo": "processo",
    "Data da Distribuição": "data_distribuicao",
    "Classe Judicial": "classe",
    "Assunto": "assunto",
    "Jurisdição": "jurisdicao",
    "Órgão Julgador": "orgao_julgador",
    "Endereço": "endereco_orgao",
}


def norm_ws(text: str | None) -> str | None:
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

    É o painel do órgão julgador:
    ``<b>Órgão Julgador</b><br/>valor<div><b>Endereço</b><br/>valor</div>``.
    """
    rotulo: str | None = None
    textos: list[str] = []
    for em_negrito, texto in _iterar_textos_em_negrito(value_el):
        if em_negrito:
            if rotulo is not None:
                yield rotulo, norm_ws(" ".join(textos))
            rotulo, textos = norm_ws(texto), []
        elif rotulo is not None:
            textos.append(texto)
    if rotulo is not None:
        yield rotulo, norm_ws(" ".join(textos))


def pares_do_detalhe(doc: HtmlElement) -> Iterator[tuple[str | None, str | None]]:
    """Pares ``rótulo -> valor`` dos painéis ``propertyView`` do topo, com os rótulos como a página os mostra."""
    for div in css_select(doc, "div.propertyView"):
        label_el = css_first(div, ".name")
        value_el = css_first(div, ".value")
        if label_el is None or value_el is None:
            continue
        label = norm_ws(element_text(label_el))
        if label:
            yield label, norm_ws(element_text(value_el, " "))
        else:
            yield from _pares_em_negrito(value_el)


def _parse_property_views(doc: HtmlElement) -> dict[str, str | None]:
    """As colunas de ``_PROCESS_LABELS``, dos painéis do topo."""
    out: dict[str, str | None] = dict.fromkeys(_PROCESS_LABELS.values())
    for rotulo, valor in pares_do_detalhe(doc):
        key = _chave_do_rotulo(rotulo)
        if key:
            out[key] = valor
    return out


def _chave_do_rotulo(rotulo: str | None) -> str | None:
    """Coluna de saída do rótulo visível, ou ``None`` se o rótulo não interessa."""
    if not rotulo:
        return None
    return next((key for visible, key in _PROCESS_LABELS.items() if rotulo.startswith(visible)), None)


def elemento_por_sufixo(doc: HtmlElement, tag: str, suffix: str) -> HtmlElement | None:
    """O primeiro ``tag`` cujo id é ``suffix``, com ou sem o prefixo ``j_idNNN:``."""
    return next((e for e in doc.iter(tag) if f":{e.get('id')}".endswith(f":{suffix}")), None)


def _parse_polo(doc: HtmlElement, suffix: str) -> list[dict[str, str | None]]:
    """Lê a tabela de um polo como ``[{participante, situacao}, ...]``.

    Usa as duas últimas células da linha, porque há implantação com uma célula vazia antes. Só o ``<tbody>`` das
    partes: com mais de 10, o ``<tfoot>`` traz os números de página noutra tabela, que sairiam como partes.
    """
    linhas = elemento_por_sufixo(doc, "tbody", f"{suffix}:tb")
    if linhas is None:
        return []
    out: list[dict[str, str | None]] = []
    for tr in linhas.iter("tr"):
        cells = list(tr.iter("td"))
        if len(cells) < 2:
            continue
        participante = norm_ws(element_text(cells[-2], " "))
        situacao = norm_ws(element_text(cells[-1], " "))
        if participante:
            out.append({"participante": participante, "situacao": situacao})
    return out


MOV_RE = re.compile(
    r"^\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})\s*-\s*(.+?)\s*$",
    flags=re.DOTALL,
)


def data_e_hora(texto: str | None) -> dict[str, date | datetime | None]:
    """``data`` (``date``) e ``data_hora`` (``datetime``) de "dd/mm/aaaa hh:mm:ss" ou "aaaa-mm-dd hh:mm:ss.fff"."""
    data, data_hora = ler_data_e_hora_br(texto)
    if data is None:
        data, data_hora = ler_data_e_hora_iso(texto)
    return {"data": data, "data_hora": data_hora}


def _parse_movimentacoes(doc: HtmlElement) -> list[dict[str, Any]]:
    """Lê a tabela de movimentações como ``[{data, data_hora, descricao, documento}, ...]``."""
    table = elemento_por_sufixo(doc, "table", "processoEvento")
    if table is None:
        return []
    out: list[dict[str, Any]] = []
    for tr in table.iter("tr"):
        cells = list(tr.iter("td"))
        if not cells:
            continue
        mov_text = norm_ws(element_text(cells[0], " "))
        if not mov_text:
            continue
        m = MOV_RE.match(mov_text)
        if m:
            data, descricao = m.group(1), norm_ws(m.group(2))
        else:
            data, descricao = None, mov_text
        documento = (
            norm_ws(element_text(cells[1], " ")) if len(cells) > 1 else None
        )
        out.append({**data_e_hora(data), "descricao": descricao, "documento": documento})
    return out


# A data é ISO (``yyyy-MM-dd``) com hora opcional; ancorá-la no formato evita
# que o ``-`` interno da data seja lido como o separador dos campos.
_DOC_RE = re.compile(
    r"ID:\s*(\d+)\s*-\s*(\d{4}-\d{2}-\d{2}(?:\s+[\d:.]+)?)\s*-\s*(.+?)$",
    flags=re.DOTALL,
)


def _parse_documentos(doc: HtmlElement) -> list[dict[str, Any]]:
    """Lê a tabela de documentos como ``[{id, data, data_hora, descricao}, ...]``.

    A linha vem como ``ID: <id> - <yyyy-MM-dd HH:MM:SS.fff> - <descricao>`` ou,
    como nos samples, sem ``ID:`` e com a data como nas movimentações
    (``<dd/mm/aaaa HH:MM:SS> - <descricao>``). Fora dos dois formatos, a linha
    vai inteira para ``descricao``.
    """
    table = elemento_por_sufixo(doc, "table", "processoDocumentoGridTab")
    if table is None:
        return []
    out: list[dict[str, Any]] = []
    for tr in table.iter("tr"):
        cells = list(tr.iter("td"))
        if not cells:
            continue
        text = norm_ws(element_text(cells[0], " ")) or ""
        # Strip the "Visualizar documentos" link prefix when present.
        text = re.sub(r"^Visualizar documentos\s*", "", text, flags=re.IGNORECASE)
        text = text.strip(" |")
        if not text:
            continue
        if m := _DOC_RE.search(text):
            out.append({"id": m.group(1), **data_e_hora(norm_ws(m.group(2))), "descricao": norm_ws(m.group(3))})
        elif m := MOV_RE.match(text):
            out.append({"id": None, **data_e_hora(m.group(1)), "descricao": norm_ws(m.group(2))})
        else:
            out.append({"id": None, **data_e_hora(None), "descricao": text})
    return out


COLUNAS_DETALHE: tuple[str, ...] = (
    *_PROCESS_LABELS.values(),
    "polo_ativo",
    "polo_passivo",
    "outros_interessados",
    "movimentacoes",
    "documentos",
)
"""Colunas de :func:`parse_detail`, que o DataFrame do ``cpopg`` traz mesmo sem nenhum CNJ lido."""


def parse_detail(html: str) -> dict[str, Any]:
    """Lê o detalhe como um registro plano, com as colunas de ``COLUNAS_DETALHE``.

    Seção ausente sai como lista vazia ou ``None``, sem erro: página sob sigilo
    ou incompleta ainda rende uma linha.
    """
    doc = parse_html(html)
    record: dict[str, Any] = _parse_property_views(doc)
    record["polo_ativo"] = _parse_polo(doc, "processoPartesPoloAtivoResumidoList")
    record["polo_passivo"] = _parse_polo(doc, "processoPartesPoloPassivoResumidoList")
    record["outros_interessados"] = _parse_polo(doc, "processoParteOutrosInteressadosResumidoList")
    record["movimentacoes"] = _parse_movimentacoes(doc)
    record["documentos"] = _parse_documentos(doc)
    return record
