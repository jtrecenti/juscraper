"""Parser das páginas de resultados da busca de jurisprudência do STM."""
from __future__ import annotations

import re

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import desfazer_mojibake, traduzir_c1_cp1252
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.html import HtmlElement, css_select, element_text, parse_html
from juscraper.core.tabelas import coerce_br_date_columns

COLUNAS = [
    "processo",
    "classe",
    "relator",
    "relator_acordao",
    "revisor",
    "assunto",
    "data_autuacao",
    "data_julgamento",
    "data_publicacao",
    "ementa",
    "url_inteiro_teor",
    "id_documento",
    "modais",
]
_COLUNAS_DE_DATA = ["data_autuacao", "data_julgamento", "data_publicacao"]

# Campos que o portal marca com ``data-id``: coluna -> valor do atributo.
_CAMPOS_DATA_ID = {
    "processo": "numero_processo",
    "classe": "classe",
    "relator": "ministro_relator",
    "relator_acordao": "ministro_relator_acordao",
    "data_autuacao": "data_autuacao",
    "data_julgamento": "data_julgamento",
    "data_publicacao": "data_publicacao",
    "ementa": "ementa",
    "id_documento": "id",
}
# Campos sem ``data-id``, reconhecidos pelo rótulo do ``<dt>``.
_CAMPOS_ROTULO = {"revisor": "Revisor(a):", "assunto": "Assuntos:"}
_URL_INTEIRO_TEOR = re.compile(r"openInteiroTeor\('([^']+)'\)")


# Página do WAF, servida com HTTP 200 no lugar do portal.
MARCA_DO_WAF = "<title>Request Rejected</title>"
_WAF_SUPPORT_ID = re.compile(r"support ID is:\s*(\d+)")


def levantar_se_bloqueio(html: str, url: str | None = None) -> None:
    """Levanta :class:`BotChallengeBlockedError` se ``html`` for a página "Request Rejected" do WAF.

    O WAF do STM recusa o pedido com HTTP 200 e essa página. Em 16/11/2026,
    recusou todos os pedidos de um IP de datacenter fora do Brasil.
    """
    if MARCA_DO_WAF not in html:
        return
    support_id = _WAF_SUPPORT_ID.search(html)
    onde = f" em {url}" if url else ""
    raise BotChallengeBlockedError(
        "STM",
        url or "",
        reference=support_id.group(1) if support_id else None,
        bot_manager="WAF",
        mensagem=(
            f"O WAF do STM recusou a requisição{onde} (página 'Request Rejected', com HTTP 200). "
            "O bloqueio depende do IP de origem; tente de outra conexão, como uma residencial no Brasil."
        ),
    )


def desfazer_windows_1252(texto: str) -> str:
    r"""O texto sem o mojibake da origem e com as aspas e os travessões do windows-1252 como caracteres.

    O mojibake (:func:`~juscraper.common.texto.desfazer_mojibake`) sai
    antes, porque o controle C1 cru pode ser o segundo byte de um par
    (``"GALVÃ\x83O"``); os controles soltos (``"ALÍNEA \x93E\x94"``) saem
    depois, por :func:`~juscraper.common.texto.traduzir_c1_cp1252`. É o
    texto da aba de processos e das movimentações. O JSON do eproc de 2º grau
    não traz nem um nem outro (coleta de 05/12/2026), e o ``html`` dos modais
    fica como veio.
    """
    return traduzir_c1_cp1252(desfazer_mojibake(texto))


def _texto(tag: HtmlElement | None) -> str | None:
    return element_text(tag).strip() or None if tag is not None else None


def _parse_documento(painel: HtmlElement, por_data_id: dict[str, HtmlElement]) -> dict[str, str | list[str] | None]:
    linha: dict[str, str | list[str] | None] = {
        coluna: _texto(por_data_id.get(data_id)) for coluna, data_id in _CAMPOS_DATA_ID.items()
    }
    dts = {element_text(dt): dt for dt in painel.iter("dt")}
    for coluna, rotulo in _CAMPOS_ROTULO.items():
        dt = dts.get(rotulo)
        dd = next(dt.itersiblings("dd"), None) if dt is not None else None
        linha[coluna] = _texto(dd)
    botoes = list(painel.iter("button"))
    url = _URL_INTEIRO_TEOR.search(" ".join(botao.get("onclick") or "" for botao in botoes))
    linha["url_inteiro_teor"] = url.group(1) if url else None
    linha["modais"] = _modais(botoes)
    return linha


def _modais(botoes: list[HtmlElement]) -> list[str]:
    """Os tipos dos modais do painel (``data-type`` de cada botão que abre um), na ordem do portal."""
    return [
        str(data_type)
        for botao in botoes
        if (data_type := botao.get("data-type")) is not None and "carregarModal" in (botao.get("onclick") or "")
    ]


def cjsg_parse_manager(paginas: list[str]) -> pd.DataFrame:
    r"""Extrai os documentos das páginas baixadas por ``cjsg_download``.

    Cada documento é um ``div.panel`` com o número do processo em
    ``data-id="numero_processo"``; os demais painéis da página (dicas, janela
    modal) não têm esse campo e ficam de fora. As datas viram ``date``; o
    restante sai como o portal publica, menos os códigos do windows-1252 que o
    portal põe no texto como controles C1 (``\x93``, ``\x94``, ``\x96``...),
    que voltam a ser as aspas e os travessões (“ ” –) por
    :func:`~juscraper.common.texto.traduzir_c1_cp1252`.

    Raises:
        BotChallengeBlockedError: Uma página é a "Request Rejected" do WAF,
            como no download.
    """
    linhas: list[dict[str, str | list[str] | None]] = []
    for html in paginas:
        levantar_se_bloqueio(html)
        doc = parse_html(traduzir_c1_cp1252(html))
        for painel in css_select(doc, "div.panel"):
            por_data_id: dict[str, HtmlElement] = {}
            for el in css_select(painel, "[data-id]"):
                chave = el.get("data-id")
                if chave is not None:
                    por_data_id.setdefault(chave, el)
            if "numero_processo" in por_data_id:
                linhas.append(_parse_documento(painel, por_data_id))
    df = pd.DataFrame(linhas, columns=COLUNAS)
    return coerce_br_date_columns(df, _COLUNAS_DE_DATA)
