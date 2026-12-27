"""Lê o HTML da pesquisa de jurisprudência do TJTO."""

from __future__ import annotations

import re

from juscraper.common.avisos import avisar
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import html_para_texto
from juscraper.core.html import (
    HtmlElement,
    css_first,
    css_select,
    element_text,
    inner_html,
    parse_html,
    remover_elemento,
)
from juscraper.core.tabelas import coerce_br_date_columns
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao


def _extract_uuid(container: HtmlElement) -> str:
    """O UUID do documento."""
    btn = css_first(container, "[data-id]")
    return str(btn.get("data-id") or "") if btn is not None else ""


def _extract_processo(container: HtmlElement) -> str:
    """O número do processo, como o portal o formata."""
    btn = css_first(container, ".label-processo")
    if btn is not None:
        text: str = element_text(btn, strip=True)
        match = re.search(r"[\d.-]+", text)
        return str(match.group(0)) if match else text
    return ""


def _extract_processo_link(container: HtmlElement) -> str:
    """O link para a página do processo no eproc."""
    link = css_first(container, 'a[href*="eproc"]')
    return str(link.get("href") or "") if link is not None else ""


def _extract_table_fields(container: HtmlElement) -> dict:
    """Os pares rótulo e valor da tabela do resultado."""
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


def _rodape(conteudo: HtmlElement) -> HtmlElement | None:
    """O rodapé de citação dos acórdãos: o ``<b>`` que fecha ``div.content_ementa`` e começa por "(TJTO"."""
    ultimo = conteudo[-1] if len(conteudo) else None
    if ultimo is None or ultimo.tag != "b" or not element_text(ultimo, strip=True).startswith("(TJTO"):
        return None
    return ultimo


def _texto(conteudo: HtmlElement, *, acordao: bool) -> str | None:
    """O texto de ``div.content_ementa``; nos acórdãos, sem o "1" solto e o rodapé de citação.

    Nos acórdãos, o portal fecha a ementa com um "1" solto e o rodapé
    ``<b>(TJTO , Classe, processo, Rel. ..., julgado em ...)</b>``, que o
    ``ementa.php`` devolve à parte, em ``rodape_ementa``. Sem os dois, o texto é
    o ``ementa`` do ``ementa.php`` (conferido nas amostras de 22/12/2026). Nas
    decisões monocráticas e nas sentenças, o texto é a decisão inteira, até a
    assinatura, e fica como veio.
    """
    rodape = _rodape(conteudo) if acordao else None
    if rodape is not None:
        remover_elemento(rodape)
    texto = html_para_texto(inner_html(conteudo))
    # O "1" solto veio colado à ementa em todos os 99 acórdãos das amostras: se o
    # portal deixar de mandá-lo, a ementa que termina no dígito 1 o perde.
    if rodape is not None and texto and texto.endswith("1"):
        texto = texto[:-1].rstrip()
    return texto or None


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
    "instancia", "tipo_decisao", "relator", "data_autuacao", "data_julgamento",
    "processo_link", "ementa", "inteiro_teor",
]

#: A competência das decisões das turmas recursais, que o portal guarda junto das de 1º grau.
COMPETENCIA_DAS_TURMAS = "TURMAS RECURSAIS"


#: Rótulo da tabela de cada documento -> coluna. No 2º grau o magistrado vem
#: como "Relator"; no 1º grau (``cjpg``), como "Juiz" (17/12/2026).
_ROTULOS = {
    "Classe": "classe",
    "Tipo Julgamento": "tipo_julgamento",
    "Assunto(s)": "assunto",
    "Competência": "competencia",
    "Relator": "relator",
    "Juiz": "relator",
    "Data Autuação": "data_autuacao",
    "Data Julgamento": "data_julgamento",
}


#: ``type_minuta`` de cada ``tipo_documento``, no corpo da busca e nas abas da página.
TYPE_MINUTA_MAP = {
    "acordaos": "1",
    "decisoes": "2",
    "sentencas": "3",
}


#: O tipo de cada aba do ``cjsg``. No 1º grau, "decisoes" são as do juiz fora da sentença: o ``cjpg`` tira a coluna.
_TIPO_DA_ABA: dict[str | None, TipoDaDecisao] = {
    TYPE_MINUTA_MAP["acordaos"]: "acordao",
    TYPE_MINUTA_MAP["decisoes"]: "monocratica",
    TYPE_MINUTA_MAP["sentencas"]: "sentenca",
}


def _aba_ativa(doc: HtmlElement) -> str | None:
    """O ``type_minuta`` da aba ativa (:data:`TYPE_MINUTA_MAP`); ``None`` sem ela."""
    ativa = css_first(doc, "li[type_minuta] a.active")
    pai = ativa.getparent() if ativa is not None else None
    return pai.get("type_minuta") if pai is not None else None


def _tipo_da_decisao(aba: str | None, conteudo: HtmlElement | None) -> TipoDaDecisao | None:
    """O tipo pela aba; sem a aba ativa, o rodapé de citação, que só os acórdãos têm, decide."""
    if aba is not None:
        return _TIPO_DA_ABA.get(aba)
    return "acordao" if conteudo is not None and _rodape(conteudo) is not None else None


def _instancia(linha: dict[str, str | None]) -> Instancia | None:
    """Turma recursal pela competência; ``None`` nas demais do 1º grau, que o link do processo no eproc mostra."""
    if linha["competencia"] == COMPETENCIA_DAS_TURMAS:
        return "turma_recursal"
    return None if "/1G/" in (linha["processo_link"] or "") else "segundo_grau"


def _parse_single_page(html: str, desconhecidos: set[str]) -> list[dict]:
    """Os resultados de uma página, um dicionário por documento.

    Acrescenta a ``desconhecidos`` os rótulos da tabela fora de :data:`_ROTULOS`,
    cujo valor não vai para nenhuma coluna.
    """
    doc = parse_html(html)
    aba = _aba_ativa(doc)
    containers = _documentos(doc) or []
    results = []
    for container in containers:
        resultado: dict[str, str | None] = dict.fromkeys(_ROTULOS.values(), "")
        for rotulo, valor in _extract_table_fields(container).items():
            coluna = _ROTULOS.get(rotulo)
            if coluna is None:
                desconhecidos.add(rotulo)
            else:
                resultado[coluna] = valor
        resultado.update(
            processo=_extract_processo(container),
            uuid=_extract_uuid(container),
            processo_link=_extract_processo_link(container),
        )
        resultado["instancia"] = _instancia(resultado)
        # Nos acórdãos, o texto é a ementa; nas outras abas, a decisão inteira.
        conteudo = css_first(container, ".content_ementa")
        resultado["tipo_decisao"] = _tipo_da_decisao(aba, conteudo)
        acordao = resultado["tipo_decisao"] == "acordao"
        texto = None if conteudo is None else _texto(conteudo, acordao=acordao)
        resultado.update(ementa=texto if acordao else None, inteiro_teor=None if acordao else texto)
        results.append(resultado)
    return results


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por documento das páginas HTML.

    Args:
        resultados_brutos: Páginas HTML, uma string por página.

    Avisos:
        ``UserWarning``: Rótulo fora de :data:`_ROTULOS` na tabela de um
        documento (o portal renomeou ou acrescentou um campo).
    """
    all_results = []
    desconhecidos: set[str] = set()
    for html in resultados_brutos:
        all_results.extend(_parse_single_page(html, desconhecidos))
    if desconhecidos:
        avisar(
            f"TJTO: rótulo(s) da tabela de resultados que o juscraper não reconhece: "
            f"{', '.join(sorted(desconhecidos))}. O valor deles fica fora do DataFrame, "
            "e a coluna correspondente pode ter vindo vazia."
        )

    df = pd.DataFrame(all_results, columns=_COLUNAS)
    return coerce_br_date_columns(df, ["data_julgamento", "data_autuacao"])


def cjpg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """As linhas de :func:`cjsg_parse_manager` sem as das turmas recursais, que o portal guarda junto do 1º grau."""
    df = cjsg_parse_manager(resultados_brutos)
    return df[df["instancia"] != "turma_recursal"].drop(columns=["instancia", "tipo_decisao"]).reset_index(drop=True)
