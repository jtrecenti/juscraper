"""Parse raw HTML results from the TJPI jurisprudence search."""
import re

import pandas as pd

from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html
from juscraper.core.parse_utils import coerce_br_date_columns, normalizar_texto


def _extract_field(text: str, field: str) -> str | None:
    """Extract a named field from the full-text decision block."""
    pattern = rf"{field}\s*[:\s]*\s*(.+?)(?=\n[A-Z\(\[]|$)"
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None


def _extrair_campos_inteiro_teor(full_text: str, summary_div: HtmlElement | None) -> dict:
    campos: dict = {"inteiro_teor": full_text}
    if processo := re.search(r"PROCESSO\s*(?:N[oº°]?\s*:?\s*)?(\d[\d.-]+)", full_text, re.IGNORECASE):
        campos["processo"] = processo.group(1).strip()
    if classe := re.search(r"CLASSE:\s*(.+?)(?:\s*\(\d+\))", full_text, re.IGNORECASE):
        campos["classe"] = classe.group(1).strip()
    if assunto := re.search(r"ASSUNTO\(?S?\)?\s*:\s*\[(.+?)\]", full_text, re.IGNORECASE):
        campos["assunto"] = assunto.group(1).strip()
    if ementa_match := re.search(r"Ementa:\s*(.+?)(?:\.\s+[IVX]+\.\s|$)", full_text, re.IGNORECASE | re.DOTALL):
        campos["ementa"] = ementa_match.group(1).strip()
    elif summary_div is not None:
        campos["ementa"] = normalizar_texto(element_text(summary_div, strip=True)[:2000])
    return campos


def _texto_direto(div: HtmlElement) -> str | None:
    if div.text is not None:
        return div.text
    return next((c.tail for c in div if c.tail is not None), None)


def _parse_item(item_div: HtmlElement) -> dict:
    """Parse a single result item from the TJPI search page."""
    result = {}

    badge = next((s for s in item_div.iter("span") if "badge" in (s.get("class") or "")), None)
    if badge is not None:
        result["tipo"] = element_text(badge, strip=True)

    h6 = next(item_div.iter("h6"), None)
    if h6 is not None and (date_match := re.search(r"(\d{2}/\d{2}/\d{4})", element_text(h6, strip=True))):
        result["data_publicacao"] = date_match.group(1)

    summary_div = css_first(item_div, "div.text-justify")
    if summary_div is not None and (visible_text := _texto_direto(summary_div)):
        result["resumo"] = normalizar_texto(visible_text.strip())

    hidden_div = css_first(item_div, "div.d-none")
    if hidden_div is not None:
        full_text = normalizar_texto(element_text(hidden_div, strip=True))
        result.update(_extrair_campos_inteiro_teor(full_text, summary_div))

    return result


# Colunas da busca sem resultado, as mesmas da busca com resultados. Com
# resultados, as colunas saem dos rótulos que cada decisão traz.
_COLUNAS = [
    "processo", "tipo", "classe", "assunto", "data_publicacao", "ementa", "resumo",
    "inteiro_teor",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Extract relevant data from the raw TJPI HTML responses.

    Returns a DataFrame with the decisions.

    Args:
        resultados_brutos: List of raw HTML strings from the TJPI search.
    """
    registros = []
    for html in resultados_brutos:
        doc = parse_html(html)
        items = css_select(doc, 'div[data-controller="clipboard reveal"]')
        for item in items:
            registro = _parse_item(item)
            if registro:
                registros.append(registro)

    if not registros:
        return pd.DataFrame(columns=_COLUNAS)
    df = pd.DataFrame(registros)

    coerce_br_date_columns(df, ["data_publicacao"])

    principais = [
        "processo", "tipo", "classe", "assunto",
        "data_publicacao", "ementa",
    ]
    cols_principais = [c for c in principais if c in df.columns]
    cols_restantes = [c for c in df.columns if c not in principais]
    df = df[cols_principais + cols_restantes]
    return df
