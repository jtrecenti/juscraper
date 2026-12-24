"""Lê as respostas da pesquisa de jurisprudência do TJRJ."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

import pandas as pd

from juscraper.common.texto import campo_de_texto, html_para_texto

_DATE_RE = re.compile(r"/Date\((-?\d+)\)/")


def _parse_aspnet_date(raw: object) -> date | None:
    if not isinstance(raw, str):
        return None
    match = _DATE_RE.search(raw)
    if not match:
        return None
    try:
        millis = int(match.group(1))
    except ValueError:
        return None
    if millis <= 0:
        return None
    return datetime.fromtimestamp(millis / 1000, tz=timezone.utc).date()


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "cod_documento", "processo", "numero_antigo", "classe", "tipo_documento",
    "orgao_julgador", "relator", "data_julgamento", "data_publicacao", "ementa",
    "arq_ged", "segredo_justica",
]


def _texto(doc: dict) -> str | None:
    """``TextoSemFormat``, o texto sem a marcação da busca, ou, sem ele, ``Texto``; o que não é texto não conta."""
    processo = doc.get("NumProcCnj") or doc.get("Processo")
    return campo_de_texto(doc, "TextoSemFormat", processo) or campo_de_texto(doc, "Texto", processo)


def _arq_ged(doc: dict) -> str | None:
    """A chave do inteiro teor; ``None`` sem documento ou sem o portal dizer que não há segredo de justiça.

    No segredo, o JSON traz a chave, mas a página do portal põe "em Segredo
    de Justiça" no lugar do link; a chave não sai para que ninguém peça o
    documento que o portal não oferece.
    """
    if doc.get("IndSegJust") is not False:
        return None
    return doc.get("ArqGed") or None


def cjsg_parse(raw_pages: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por documento das páginas JSON."""
    rows: list = []
    for page in raw_pages:
        if not page:
            continue
        rows.extend(
            {
                "cod_documento": doc.get("CodDoc"),
                "processo": doc.get("NumProcCnj") or doc.get("Processo"),
                "numero_antigo": doc.get("NumAntigo"),
                "classe": doc.get("Classe") or doc.get("DescrRecurso"),
                "tipo_documento": doc.get("DescrTipDoc"),
                "orgao_julgador": doc.get("NomeOrgJulg"),
                "relator": doc.get("NomeMagRel"),
                "data_julgamento": _parse_aspnet_date(doc.get("DtHrMov")),
                "data_publicacao": _parse_aspnet_date(doc.get("DtHrPubl")),
                # O texto vem com um parágrafo por linha (``\n``), sem ``<br>``.
                "ementa": html_para_texto(_texto(doc), preservar_quebras=True) or "",
                "arq_ged": _arq_ged(doc),
                "segredo_justica": doc.get("IndSegJust"),
            }
            for doc in page.get("DocumentosConsulta", []) or []
        )
    return pd.DataFrame(rows, columns=_COLUNAS)
