"""Parser do detalhe (``Detalhes do Processo``) do eproc do TRF6.

A capa é um ``<fieldset>`` de pares ``<dt>``/``<dd id="txtXXX">``; assuntos,
partes e eventos são tabelas ``infraTable``. A de eventos repete o
``summary="Assuntos"``, então as duas se separam pelo cabeçalho.
"""
from __future__ import annotations

import re
from typing import Any

from juscraper.common.cnj import CNJ_FORMATADO_RE
from juscraper.common.datas import ler_data_e_hora_br
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html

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
    """Pares ``<dt>``/``<dd>`` do fieldset ``Capa do Processo``."""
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
    """Lê a tabela de assuntos (``Código | Descrição | Principal``)."""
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


def _tabela_de_partes(doc: HtmlElement) -> HtmlElement | None:
    """A tabela ``Partes e Representantes`` da página, ou ``None`` sem ela."""
    return next((t for t in doc.iter("table") if t.get("summary") == "Partes e Representantes"), None)


def _rotulos_da_faixa(ths: list[HtmlElement]) -> list[str]:
    """Os rótulos de polo dos ``<th>`` de uma faixa da tabela de partes, com ``""`` no ``<th>`` vazio."""
    return [_norm_ws(element_text(th, " ")) or "" for th in ths]


def _parse_partes(
    doc: HtmlElement,
) -> dict[str, list[dict[str, str | None]]]:
    """Lê a tabela ``Partes e Representantes`` como ``{rótulo do polo: [{descricao}, ...]}``.

    Faixas de um ou dois ``<th>`` (ver :func:`_par_de_polos`) alternam com as linhas das partes.
    """
    poles: dict[str, list[dict[str, str | None]]] = {}
    tbl = _tabela_de_partes(doc)
    if tbl is None:
        return poles
    current_keys: list[str] = []
    for tr in tbl.iter("tr"):
        ths = list(tr.iter("th"))
        tds = list(tr.iter("td"))
        if ths and not tds:
            current_keys = _rotulos_da_faixa(ths)
            for key in current_keys:
                poles.setdefault(key, [])
        elif tds and current_keys:
            _anexar_celulas_partes(poles, current_keys, tds)
    return poles


_POLOS_DE_TERCEIROS = frozenset({"MPF", "PERITO"})


def _par_de_polos(doc: HtmlElement) -> tuple[str, str] | None:
    """Rótulos (ativo, passivo) da faixa de dois ``<th>`` da tabela de partes, ou ``None`` sem ela.

    O rótulo muda com a classe (``AUTOR``/``RÉU``, ``EXEQUENTE``/``EXECUTADO``);
    faixa dupla com ``MPF`` ou ``PERITO`` não é a dos polos.
    """
    tbl = _tabela_de_partes(doc)
    for tr in tbl.iter("tr") if tbl is not None else ():
        ths = list(tr.iter("th"))
        if len(ths) == 2 and next(tr.iter("td"), None) is None:
            ativo, passivo = _rotulos_da_faixa(ths)
            if not {ativo, passivo} & _POLOS_DE_TERCEIROS:
                return ativo, passivo
    return None


def _parse_eventos(doc: HtmlElement) -> list[dict[str, Any]]:
    """Lê a tabela de eventos (``Evento | Data/Hora | Descrição | Usuário | Documentos``).

    A "Data/Hora" sai em ``data`` (``date``) e ``data_hora`` (``datetime``). A
    coluna de documentos fica com o texto como vem, seja a lista ou o aviso de
    que não há documento.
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
        out: list[dict[str, Any]] = []
        for tr in rows[1:]:
            cells = list(tr.iter("td", "th"))
            if len(cells) < 5:
                continue
            # Com " ", a data e a hora em nós separados (``<br>``) não se colam.
            data, data_hora = ler_data_e_hora_br(_norm_ws(element_text(cells[1], " ")))
            out.append(
                {
                    "evento": _norm_ws(element_text(cells[0], " ")),
                    "data": data,
                    "data_hora": data_hora,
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
    "data_hora_autuacao",
    "assuntos",
    "polo_ativo",
    "polo_passivo",
    "mpf",
    "perito",
    "movimentacoes",
)
"""Colunas de :func:`parse_detail`, que o DataFrame do ``cpopg`` traz mesmo sem nenhum CNJ lido."""


def parse_detail(html: str) -> dict[str, Any]:
    """Lê o detalhe como um registro plano, com as colunas de ``COLUNAS_DETALHE``.

    ``data_autuacao`` e ``data_hora_autuacao`` saem com o mesmo texto
    ("dd/mm/aaaa hh:mm:ss"): a tabela do client lê o ``date`` da primeira e o
    ``datetime`` da segunda.

    Polo ausente sai como lista vazia. ``polo_ativo`` e ``polo_passivo`` vêm da
    posição na faixa de dois ``<th>`` (:func:`_par_de_polos`), qualquer que seja
    o rótulo; sem ela, dos rótulos ``AUTOR`` e ``RÉU``.
    """
    doc = parse_html(html)
    record: dict[str, Any] = _parse_capa(doc)
    record["data_hora_autuacao"] = record["data_autuacao"]
    record["assuntos"] = _parse_assuntos(doc)
    poles = _parse_partes(doc)
    ativo, passivo = _par_de_polos(doc) or ("AUTOR", "RÉU")
    record["polo_ativo"] = poles.get(ativo, [])
    record["polo_passivo"] = poles.get(passivo, [])
    record["mpf"] = poles.get("MPF", [])
    record["perito"] = poles.get("PERITO", [])
    record["movimentacoes"] = _parse_eventos(doc)
    return record


def parse_relacionados(html: str) -> list[dict[str, str]]:
    """Os "Processos relacionados" da capa, com as colunas do outro processo na tabela de ``vinculos``.

    O número vem com o sistema de origem quando a página dá o link dele ("1004217-60.2023.4.06.0000/TRF"), e a
    relação sai como a página a escreve ("Dependente", "Relacionado no 2o. grau"). O número repetido sai uma vez,
    com as relações separadas por "; ". Sem relacionados, a página não traz a seção nem diz que não há. O número
    fora do formato CNJ sai em ``id_vinculado``, como veio.

    Raises:
        ValueError: A seção não tem linhas, ou uma delas não tem as três células (número, separador e relação).
    """
    doc = parse_html(html)
    if css_first(doc, "#lblProcRel") is None:
        return []
    relacoes: dict[tuple[str, str], list[str]] = {}
    for tr in css_select(doc, "#tableRelacionado tr"):
        celulas = [_norm_ws(element_text(td, " ")) or "" for td in tr.iter("td")]
        if not celulas:  # o portal abre um ``<tr>`` vazio antes de cada linha
            continue
        numero, _separador, relacao = celulas
        cnj = CNJ_FORMATADO_RE.search(numero)
        do_numero = relacoes.setdefault(("processo_vinculado", cnj.group()) if cnj else ("id_vinculado", numero), [])
        if relacao not in do_numero:
            do_numero.append(relacao)
    if not relacoes:
        raise ValueError("a seção Processos relacionados veio sem nenhum processo")
    return [
        {"sentido": "relacionado", coluna: numero, "relacao": "; ".join(textos)}
        for (coluna, numero), textos in relacoes.items()
    ]
