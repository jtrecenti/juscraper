"""HTML parser for TRF6 eproc ``Detalhes do Processo`` pages.

The detail page uses the SEI/Infra component framework: the cover panel is
a ``<fieldset>`` with ``<dt id="lblXXX">label</dt><dd id="txtXXX">value</dd>``
pairs, and the variable-length sections (assuntos, partes, eventos) are
``<table class="infraTable">``. Two of those tables share ``summary="Assuntos"``
because the eventos table inherits the same summary via copy/paste in the
source — they're disambiguated by the header row text.
"""
from __future__ import annotations

import re
from typing import Any

from juscraper.core.html import HtmlElement, element_text, parse_html

# ``<dd id="...">`` -> output key. We key off the ``dd`` ID rather than the
# label text so the parser is encoding-agnostic (labels carry latin-1 bytes).
_CAPA_FIELD_IDS = {
    "txtNumProcesso": "processo",
    "txtAutuacao": "data_autuacao",
    "txtSituacao": "situacao",
    "txtMagistrado": "relator",
    "txtClasse": "classe",
}

# ``orgaoJulgador`` doesn't have a stable ``txt*`` ID in this deployment;
# match the label text suffix instead.
_ORGAO_LABEL_PREFIX = "rg\xe3o Julgador"  # "Órgão Julgador" with ó as latin-1 byte


def _norm_ws(text: str | None) -> str | None:
    if text is None:
        return None
    s = re.sub(r"\s+", " ", text).strip()
    return s or None


def _proximo_irmao(el: HtmlElement, tag: str) -> HtmlElement | None:
    atual = el.getnext()
    while atual is not None and atual.tag != tag:
        atual = atual.getnext()
    return atual


def _fieldset_capa(doc: HtmlElement) -> HtmlElement | None:
    for fs in doc.iter("fieldset"):
        leg = next(fs.iter("legend"), None)
        if leg is not None and "Capa" in element_text(leg):
            return fs
    return None


def _parse_capa(doc: HtmlElement) -> dict[str, str | None]:
    """Pull dt/dd pairs from the ``Capa do Processo`` fieldset."""
    out: dict[str, str | None] = dict.fromkeys(_CAPA_FIELD_IDS.values())
    out["orgao_julgador"] = None
    fieldset = _fieldset_capa(doc)
    if fieldset is None:
        return out
    for dt in fieldset.iter("dt"):
        dd = _proximo_irmao(dt, "dd")
        if dd is None:
            continue
        dd_id = dd.get("id") or ""
        if dd_id in _CAPA_FIELD_IDS:
            out[_CAPA_FIELD_IDS[dd_id]] = _norm_ws(element_text(dd, " "))
            continue
        # Fall back to label text for fields without stable IDs (e.g.
        # órgão julgador renders as ``<dd>`` with no id in some samples).
        label_text = element_text(dt, strip=True)
        if _ORGAO_LABEL_PREFIX in label_text or "Julgador" in label_text:
            out["orgao_julgador"] = _norm_ws(element_text(dd, " "))
    return out


def _parse_assuntos(doc: HtmlElement) -> list[dict[str, str | None]]:
    """Parse the assuntos table (``Código | Descrição | Principal``)."""
    for tbl in doc.iter("table"):
        if tbl.get("summary") != "Assuntos":
            continue
        rows = list(tbl.iter("tr"))
        if not rows:
            continue
        header_cells = [element_text(c, strip=True) for c in rows[0].iter("th", "td")]
        # The eventos table also has summary="Assuntos" (same source bug);
        # disambiguate by header content.
        if not (
            header_cells
            and "digo" in header_cells[0]
            and "Principal" in (header_cells[-1] if header_cells else "")
        ):
            continue
        out: list[dict[str, str | None]] = []
        for tr in rows[1:]:
            cells = list(tr.iter("td", "th"))
            if len(cells) < 3:
                continue
            out.append(
                {
                    "codigo": _norm_ws(element_text(cells[0], " ")),
                    "descricao": _norm_ws(element_text(cells[1], " ")),
                    "principal": _norm_ws(element_text(cells[2], " ")),
                }
            )
        return out
    return []


def _anexar_celulas_partes(
    poles: dict[str, list[dict[str, str | None]]],
    keys: list[str],
    tds: list[HtmlElement],
) -> None:
    for key, td in zip(keys, tds, strict=False):
        text = _norm_ws(element_text(td, " | "))
        if text:
            poles.setdefault(key, []).append({"descricao": text})


def _parse_partes(
    doc: HtmlElement,
) -> dict[str, list[dict[str, str | None]]]:
    """Parse the ``Partes e Representantes`` table.

    The table is laid out as alternating ``<tr><th>POLE</th>...</tr>``
    header rows and ``<tr><td>...</td>...</tr>`` data rows. The header row
    can carry one or two ``<th>`` (see :func:`_par_de_polos` for the band
    with two). Returns the parties by label.
    """
    poles: dict[str, list[dict[str, str | None]]] = {}
    tbl = next((t for t in doc.iter("table") if t.get("summary") == "Partes e Representantes"), None)
    if tbl is None:
        return poles
    current_keys: list[str] = []
    for tr in tbl.iter("tr"):
        ths = list(tr.iter("th"))
        tds = list(tr.iter("td"))
        if ths and not tds:
            current_keys = [_norm_ws(element_text(th, " ")) or "" for th in ths]
            for key in current_keys:
                poles.setdefault(key, [])
        elif tds and current_keys:
            _anexar_celulas_partes(poles, current_keys, tds)
    return poles


_POLOS_DE_TERCEIROS = frozenset({"MPF", "PERITO"})


def _par_de_polos(doc: HtmlElement) -> tuple[str, str] | None:
    """Rótulos do polo ativo e do polo passivo na tabela de partes.

    A faixa dos polos tem dois ``<th>`` lado a lado: o ativo à esquerda e o
    passivo à direita, com o rótulo da classe (``AUTOR``/``RÉU`` no
    procedimento comum, ``EXEQUENTE``/``EXECUTADO`` no cumprimento de
    sentença). ``MPF`` e ``PERITO`` vêm em faixas de um ``<th>`` que ocupa as
    duas colunas, e uma faixa dupla com eles não é a dos polos. ``None``
    quando não há a faixa.
    """
    tbl = next((t for t in doc.iter("table") if t.get("summary") == "Partes e Representantes"), None)
    for tr in tbl.iter("tr") if tbl is not None else ():
        ths = list(tr.iter("th"))
        if len(ths) == 2 and next(tr.iter("td"), None) is None:
            ativo, passivo = (_norm_ws(element_text(th, " ")) or "" for th in ths)
            if not {ativo, passivo} & _POLOS_DE_TERCEIROS:
                return ativo, passivo
    return None


def _parse_eventos(doc: HtmlElement) -> list[dict[str, str | None]]:
    """Parse the eventos (movements) table.

    Header row: ``Evento | Data/Hora | Descrição | Usuário | Documentos``.
    Documents column carries either the placeholder
    ``"Evento não gerou documento(s)"`` or a list of document descriptors —
    we keep the raw text either way so the caller can post-process if
    needed.
    """
    for tbl in doc.iter("table"):
        if tbl.get("summary") != "Assuntos":
            continue
        rows = list(tbl.iter("tr"))
        if not rows:
            continue
        header_cells = [element_text(c, strip=True) for c in rows[0].iter("th", "td")]
        if not (header_cells and header_cells[0].startswith("Evento")):
            continue
        out: list[dict[str, str | None]] = []
        for tr in rows[1:]:
            cells = list(tr.iter("td", "th"))
            if len(cells) < 5:
                continue
            out.append(
                {
                    "evento": _norm_ws(element_text(cells[0], " ")),
                    "data_hora": _norm_ws(element_text(cells[1], " ")),
                    "descricao": _norm_ws(element_text(cells[2], " ")),
                    "usuario": _norm_ws(element_text(cells[3], " ")),
                    "documentos": _norm_ws(element_text(cells[4], " ")),
                }
            )
        return out
    return []


COLUNAS_DETALHE: tuple[str, ...] = (
    *_CAPA_FIELD_IDS.values(),
    "orgao_julgador",
    "assuntos",
    "polo_ativo",
    "polo_passivo",
    "mpf",
    "perito",
    "movimentacoes",
)
"""Colunas de :func:`parse_detail`, na ordem do registro.

O DataFrame do ``cpopg`` as traz mesmo quando nenhum CNJ do lote foi lido,
em vez de sair só com ``id_cnj`` e ``motivo_falha``.
"""


def parse_detail(html: str) -> dict[str, Any]:
    """Parse a TRF6 detail page into a flat record.

    Keys: ``processo``, ``data_autuacao``, ``situacao``, ``relator``,
    ``classe``, ``orgao_julgador``, ``assuntos`` (list), ``polo_ativo``,
    ``polo_passivo``, ``mpf``, ``perito`` (each a list), ``movimentacoes``
    (list). Any pole the table doesn't have comes back as an empty list.

    ``polo_ativo`` e ``polo_passivo`` vêm da posição na faixa de duas
    colunas da tabela de partes, qualquer que seja o rótulo (ver
    :func:`_par_de_polos`). Sem essa faixa, valem os rótulos ``AUTOR`` e
    ``RÉU``.
    """
    doc = parse_html(html)
    record: dict[str, Any] = _parse_capa(doc)
    record["assuntos"] = _parse_assuntos(doc)
    poles = _parse_partes(doc)
    ativo, passivo = _par_de_polos(doc) or ("AUTOR", "RÉU")
    # Keys not present default to empty lists rather than omission so the
    # DataFrame schema is stable.
    record["polo_ativo"] = poles.get(ativo, [])
    record["polo_passivo"] = poles.get(passivo, [])
    record["mpf"] = poles.get("MPF", [])
    record["perito"] = poles.get("PERITO", [])
    record["movimentacoes"] = _parse_eventos(doc)
    return record
