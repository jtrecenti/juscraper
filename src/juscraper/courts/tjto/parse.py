"""Lê o HTML da pesquisa de jurisprudência do TJTO."""
import re

import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.texto import html_para_texto
from juscraper.core.html import (
    HtmlElement,
    css_first,
    css_select,
    element_classes,
    element_text,
    inner_html,
    parse_html,
    remover_elemento,
)
from juscraper.core.tabelas import coerce_br_date_columns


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


def _texto_e_rodape(container: HtmlElement) -> tuple[str | None, bool]:
    """O texto de ``div.content_ementa``, sem o rodapé de citação, e se ele tinha o rodapé.

    Nos acórdãos, o portal fecha a ementa com um "1" solto e o rodapé
    ``<b>(TJTO , Classe, processo, Rel. ..., julgado em ...)</b>``, que o
    ``ementa.php`` devolve à parte, em ``rodape_ementa``. Sem os dois, o texto é
    o ``ementa`` do ``ementa.php`` (conferido nas amostras de 22/12/2026). Nas
    decisões monocráticas e nas sentenças, não há rodapé, e o texto é a
    decisão inteira, até a assinatura.
    """
    conteudo = css_first(container, ".content_ementa")
    if conteudo is None:
        return None, False
    rodape = next(
        (b for b in reversed(conteudo.findall("b")) if element_text(b, strip=True).startswith("(TJTO")), None
    )
    if rodape is not None:
        # O "1" solto fica no texto logo antes do rodapé, colado à ementa, e veio em
        # todos os 99 acórdãos das amostras: se o portal deixar de mandá-lo, a
        # ementa que termina no dígito 1 o perde.
        anterior = rodape.getprevious()
        antes = (conteudo.text if anterior is None else anterior.tail) or ""
        if antes.rstrip().endswith("1"):
            antes = antes.rstrip()[:-1]
            if anterior is None:
                conteudo.text = antes
            else:
                anterior.tail = antes
        remover_elemento(rodape)
    return html_para_texto(inner_html(conteudo)) or None, rodape is not None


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
    "relator", "data_autuacao", "data_julgamento", "processo_link", "ementa", "inteiro_teor",
]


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


def _aba_ativa(doc: HtmlElement) -> str | None:
    """O ``type_minuta`` da aba ativa: ``"1"`` acórdãos, ``"2"`` decisões monocráticas, ``"3"`` sentenças.

    ``None`` sem aba ativa, com a classe ``active`` no ``<li>`` ou num elemento dele.
    """
    for aba in css_select(doc, "li[type_minuta]"):
        if "active" in element_classes(aba) or css_first(aba, ".active") is not None:
            return aba.get("type_minuta")
    return None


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
        # Nos acórdãos, o texto é a ementa; nas outras abas, a decisão inteira.
        # Sem a aba ativa, o rodapé de citação, que só os acórdãos têm, decide.
        texto, com_rodape = _texto_e_rodape(container)
        acordao = aba == "1" if aba is not None else com_rodape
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
