"""Parse raw HTML results from the TJTO jurisprudence search."""
import re

import pandas as pd

from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html
from juscraper.core.parse_utils import coerce_br_date_columns


def _extract_uuid(container: HtmlElement) -> str:
    """Extract the document UUID from a result container."""
    btn = css_first(container, "[data-id]")
    return str(btn.get("data-id") or "") if btn is not None else ""


def _extract_processo(container: HtmlElement) -> str:
    """Extract the formatted process number."""
    btn = css_first(container, ".label-processo")
    if btn is not None:
        text: str = element_text(btn, strip=True)
        match = re.search(r"[\d.-]+", text)
        return str(match.group(0)) if match else text
    return ""


def _extract_processo_link(container: HtmlElement) -> str:
    """Extract the link to the process page."""
    link = css_first(container, 'a[href*="eproc"]')
    return str(link.get("href") or "") if link is not None else ""


def _extract_table_fields(container: HtmlElement) -> dict:
    """Extract key-value pairs from the result table."""
    fields: dict = {}
    table = next(container.iter("table"), None)
    if table is None:
        return fields
    for row in table.iter("tr"):
        cells = list(row.iter("td"))
        if len(cells) >= 2:
            key = element_text(cells[0], strip=True)
            value = element_text(cells[1], strip=True)
            fields[key] = value
    return fields


def _documentos(doc: HtmlElement) -> list[HtmlElement] | None:
    """Os documentos (``.container.align-self-center``) do painel ``.panel-document``; ``None`` sem o painel."""
    panel = css_first(doc, ".panel-document")
    return None if panel is None else css_select(panel, ".container.align-self-center")


def ids_dos_documentos(html: str) -> tuple[str, ...] | None:
    """O ``data-id`` de cada documento da página; ``None`` se ela não é a lista de resultados.

    A lista traz o painel ``.panel-document``; sem documentos, ela vale como
    busca vazia só com o aviso ``#message_result_empty`` ("Nenhum documento
    encontrado"), que o portal mostra também na página além do total.
    """
    doc = parse_html(html)
    documentos = _documentos(doc)
    if documentos is None:
        return None
    if not documentos and css_first(doc, "#message_result_empty") is None:
        return None
    return tuple(_extract_uuid(container) for container in documentos)


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "uuid", "classe", "tipo_julgamento", "assunto", "competencia",
    "relator", "data_autuacao", "data_julgamento", "processo_link",
]


def _parse_single_page(html: str) -> list[dict]:
    """Parse a single page of TJTO results into a list of dicts."""
    containers = _documentos(parse_html(html)) or []
    results = []
    for container in containers:
        fields = _extract_table_fields(container)
        processo = _extract_processo(container)
        uuid = _extract_uuid(container)

        resultado = {
            "processo": processo,
            "uuid": uuid,
            "classe": fields.get("Classe", ""),
            "tipo_julgamento": fields.get("Tipo Julgamento", ""),
            "assunto": fields.get("Assunto(s)", ""),
            "competencia": fields.get("Competência", ""),
            "relator": fields.get("Relator", "").strip(),
            "data_autuacao": fields.get("Data Autuação", ""),
            "data_julgamento": fields.get("Data Julgamento", ""),
            "processo_link": _extract_processo_link(container),
        }
        results.append(resultado)
    return results


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Parse raw HTML pages into a DataFrame.

    Args:
        resultados_brutos: List of raw HTML strings from cjsg_download_manager.

    Returns:
        DataFrame with the parsed results.
    """
    all_results = []
    for html in resultados_brutos:
        all_results.extend(_parse_single_page(html))

    df = pd.DataFrame(all_results, columns=_COLUNAS)
    return coerce_br_date_columns(df, ["data_julgamento", "data_autuacao"])
