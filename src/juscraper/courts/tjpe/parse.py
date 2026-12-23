"""Lê as páginas da pesquisa de jurisprudência do TJPE (+Jurisprudência) em DataFrame."""
from __future__ import annotations

import html
from datetime import date, datetime

import pandas as pd

from juscraper.common.datas import ler_data_hora_iso, ler_data_iso
from juscraper.common.texto import normalizar_texto
from juscraper.core.exceptions import PaginaInesperadaError

COLUNAS = [
    "processo",
    "numero_antigo",
    "classe",
    "assunto",
    "relator",
    "orgao_julgador",
    "data_julgamento",
    "data_publicacao",
    "data_hora_julgamento",
    "data_hora_publicacao",
    "ementa",
    "acordao",
    "decisao",
    "meio_tramitacao",
    "tipo_decisao",
    "id_documento",
]

# ``tipoSentenca`` da API; outro valor sai como veio.
_TIPO_DECISAO = {"A": "acordao", "D": "monocratica"}


def _texto(valor: object) -> str | None:
    """O texto sem as entidades HTML com que a API o entrega (``Justi&ccedil;a``); ``None`` vazio ou ausente.

    Sai também a marca de destaque da busca (``<mark>danos</mark>``), a única
    tag dos textos (18/12/2026): é da busca, não do documento, e a mesma
    decisão viria marcada de outro jeito com outro termo. As quebras de linha
    ficam (:func:`~juscraper.common.texto.normalizar_texto`).
    """
    if not isinstance(valor, str):
        return None
    sem_marca = valor.replace("<mark>", "").replace("</mark>", "")
    return normalizar_texto(html.unescape(sem_marca)).strip() or None


def _data(valor: object) -> date | None:
    """A data de ``dataJulgamentoString`` ou ``dataPublicacaoString`` (``AAAA-MM-DD``, com ou sem a hora)."""
    return ler_data_iso(valor, com_hora=True)


def _data_hora(valor: object) -> datetime | None:
    """A data com a hora de ``dataJulgamentoString`` ou ``dataPublicacaoString``; ``None`` sem a hora."""
    return ler_data_hora_iso(valor)


def data_julgamento(item: dict) -> date | None:
    """A data de julgamento de uma decisão da API, que a divisão por data confere com a janela."""
    return _data(item.get("dataJulgamentoString"))


def _linha(item: dict) -> dict:
    """Uma decisão da API nas colunas de :data:`COLUNAS`."""
    tipo = item.get("tipoSentenca")
    return {
        # O processo físico antigo pode não ter NPU: fica o número antigo.
        "processo": item.get("npu") or item.get("numAntigo"),
        "numero_antigo": item.get("numAntigo"),
        "classe": _texto(item.get("descrClasseCNJ")),
        "assunto": _texto(item.get("descrAssuntoCNJ")),
        "relator": _texto(item.get("relator")),
        "orgao_julgador": _texto(item.get("nomeOrgaoJulgador")),
        "data_julgamento": data_julgamento(item),
        "data_publicacao": _data(item.get("dataPublicacaoString")),
        "data_hora_julgamento": _data_hora(item.get("dataJulgamentoString")),
        "data_hora_publicacao": _data_hora(item.get("dataPublicacaoString")),
        "ementa": _texto(item.get("textoEmenta")),
        "acordao": _texto(item.get("textoAcordao")),
        "decisao": _texto(item.get("textoDecisao")),
        "meio_tramitacao": item.get("origem"),
        "tipo_decisao": _TIPO_DECISAO.get(tipo, tipo) if isinstance(tipo, str) else None,
        "id_documento": item.get("chave"),
    }


def cjsg_parse(raw_pages: list[dict]) -> pd.DataFrame:
    """Lê as páginas de :func:`juscraper.courts.tjpe.download.cjsg_download` em DataFrame.

    Uma linha por decisão, com as colunas de :data:`COLUNAS`, também na busca
    vazia. Os textos saem sem as entidades HTML com que a API os entrega; as
    datas, como ``date``, e a hora, quando a API a grava junto da data, em
    ``data_hora_julgamento`` e ``data_hora_publicacao`` (``datetime``).

    Raises:
        PaginaInesperadaError: Uma página sem a lista ``jurisprudencias``.
    """
    linhas: list[dict] = []
    for pagina in raw_pages:
        itens = pagina.get("jurisprudencias") if isinstance(pagina, dict) else None
        if not isinstance(itens, list):
            raise PaginaInesperadaError(
                "TJPE cjsg_parse: a página não traz a lista de decisões (jurisprudencias).",
                tribunal="TJPE",
                etapa="cjsg_parse",
            )
        linhas.extend(_linha(item) for item in itens)
    return pd.DataFrame(linhas, columns=COLUNAS)
