"""Lê o HTML da pesquisa de jurisprudência do TJPI."""

from __future__ import annotations

import re

from juscraper.common.cnj import CNJ_FORMATADO_RE
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import normalizar_texto
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html
from juscraper.core.tabelas import coerce_br_date_columns

#: O link de cada decisão, ``/jurisprudences/<id>/public``.
_LINK_DA_DECISAO = re.compile(r"/jurisprudences/(\d+)/public")


def _extrair_campos_inteiro_teor(full_text: str) -> dict:
    campos: dict = {"inteiro_teor": full_text}
    if classe := re.search(r"CLASSE:\s*(.+?)(?:\s*\(\d+\))", full_text, re.IGNORECASE):
        campos["classe"] = classe.group(1).strip()
    if assunto := re.search(r"ASSUNTO\(?S?\)?\s*:\s*\[(.+?)\]", full_text, re.IGNORECASE):
        campos["assunto"] = assunto.group(1).strip()
    if ementa_match := re.search(r"Ementa:\s*(.+?)(?:\.\s+[IVX]+\.\s|$)", full_text, re.IGNORECASE | re.DOTALL):
        campos["ementa"] = ementa_match.group(1).strip()
    return campos


# As reticências que a página põe, numa linha própria, depois do trecho cortado.
_RETICENCIAS_DO_TRECHO = re.compile(r"\s*\n\s*\.\.\.$")


def _texto_visivel(div: HtmlElement) -> str:
    """O resumo que a página mostra: o texto do bloco, com os termos destacados, até o ``div`` do inteiro teor.

    As reticências do corte ficam, na mesma linha, para que o trecho não pareça completo.
    """
    partes = [div.text or ""]
    for filho in div:
        if filho.tag == "div":
            break
        partes += (element_text(filho), filho.tail or "")
    return normalizar_texto(_RETICENCIAS_DO_TRECHO.sub(" ...", "".join(partes).strip()))


def _id_documento(item_div: HtmlElement) -> dict:
    """``{"id_documento": <id>}``, do link da decisão; vazio sem ele."""
    links = (_LINK_DA_DECISAO.search(a.get("href") or "") for a in item_div.iter("a"))
    return next(({"id_documento": link.group(1)} for link in links if link), {})


def _parse_item(item_div: HtmlElement) -> dict:
    """Os campos de um resultado da página de busca."""
    result = {}

    badge = next((s for s in item_div.iter("span") if "badge" in (s.get("class") or "")), None)
    if badge is not None:
        result["tipo"] = element_text(badge, strip=True)

    h6 = next(item_div.iter("h6"), None)
    if h6 is not None and (date_match := re.search(r"(\d{2}/\d{2}/\d{4})", element_text(h6, strip=True))):
        result["data_publicacao"] = date_match.group(1)

    summary_div = css_first(item_div, "div.text-justify")
    if summary_div is not None and (resumo := _texto_visivel(summary_div)):
        result["resumo"] = resumo

    hidden_div = css_first(item_div, "div.d-none")
    if hidden_div is not None:
        full_text = normalizar_texto(element_text(hidden_div, strip=True))
        result.update(_extrair_campos_inteiro_teor(full_text))
        if "ementa" not in result and "resumo" in result:  # sem "Ementa:" no inteiro teor, o trecho visível
            result["ementa"] = result["resumo"]

    # O título traz o assunto e o CNJ; o texto da decisão nem sempre traz "Processo nº", e o
    # número que segue o rótulo pode ser outro (o de origem citado na decisão).
    h5 = next(item_div.iter("h5"), None)
    if h5 is not None and (cnj := CNJ_FORMATADO_RE.search(element_text(h5))):
        result["processo"] = cnj.group()

    return result | _id_documento(item_div)


# Colunas da busca sem resultado, as mesmas da busca com resultados. Com
# resultados, as colunas saem dos rótulos que cada decisão traz.
_COLUNAS = [
    "processo", "tipo", "classe", "assunto", "data_publicacao", "ementa", "resumo",
    "inteiro_teor", "id_documento",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por decisão das páginas HTML.

    Args:
        resultados_brutos: O HTML de cada página da busca.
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
