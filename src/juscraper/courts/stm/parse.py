"""Parser das páginas de resultados da busca de jurisprudência do STM."""
from __future__ import annotations

import re

import pandas as pd
from bs4 import BeautifulSoup, Tag

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.parse_utils import coerce_br_date_columns, desfazer_mojibake, traduzir_c1_cp1252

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

    O mojibake (:func:`~juscraper.core.parse_utils.desfazer_mojibake`) sai
    antes, porque o controle C1 cru pode ser o segundo byte de um par
    (``"GALVÃ\x83O"``); os controles soltos (``"ALÍNEA \x93E\x94"``) saem
    depois, por :func:`~juscraper.core.parse_utils.traduzir_c1_cp1252`. É o
    texto da aba de processos e das movimentações.
    """
    return traduzir_c1_cp1252(desfazer_mojibake(texto))


def _texto(tag: Tag | None) -> str | None:
    return tag.get_text().strip() or None if tag else None


def _parse_documento(painel: Tag) -> dict[str, str | list[str] | None]:
    linha: dict[str, str | list[str] | None] = {
        coluna: _texto(painel.find(None, {"data-id": data_id})) for coluna, data_id in _CAMPOS_DATA_ID.items()
    }
    for coluna, rotulo in _CAMPOS_ROTULO.items():
        dt = painel.find("dt", string=rotulo)
        linha[coluna] = _texto(dt.find_next_sibling("dd")) if dt else None
    url = _URL_INTEIRO_TEOR.search(" ".join(str(botao.get("onclick", "")) for botao in painel.find_all("button")))
    linha["url_inteiro_teor"] = url.group(1) if url else None
    linha["modais"] = _modais(painel)
    return linha


def _modais(painel: Tag) -> list[str]:
    """Os tipos dos modais do painel (``data-type`` de cada botão que abre um), na ordem do portal."""
    return [
        str(botao["data-type"])
        for botao in painel.find_all("button", attrs={"data-type": True})
        if "carregarModal" in str(botao.get("onclick", ""))
    ]


def cjsg_parse_manager(paginas: list[str]) -> pd.DataFrame:
    r"""Extrai os documentos das páginas baixadas por ``cjsg_download``.

    Cada documento é um ``div.panel`` com o número do processo em
    ``data-id="numero_processo"``; os demais painéis da página (dicas, janela
    modal) não têm esse campo e ficam de fora. As datas viram ``date``; o
    restante sai como o portal publica, menos os códigos do windows-1252 que o
    portal põe no texto como controles C1 (``\x93``, ``\x94``, ``\x96``...),
    que voltam a ser as aspas e os travessões (“ ” –) por
    :func:`~juscraper.core.parse_utils.traduzir_c1_cp1252`.

    Raises:
        BotChallengeBlockedError: Uma página é a "Request Rejected" do WAF,
            como no download.
    """
    linhas: list[dict[str, str | list[str] | None]] = []
    for html in paginas:
        levantar_se_bloqueio(html)
        soup = BeautifulSoup(traduzir_c1_cp1252(html), "html.parser")
        linhas.extend(
            _parse_documento(painel)
            for painel in soup.select("div.panel")
            if painel.find(None, {"data-id": "numero_processo"})
        )
    df = pd.DataFrame(linhas, columns=COLUNAS)
    return coerce_br_date_columns(df, _COLUNAS_DE_DATA)
