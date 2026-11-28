"""Linhas do DataFrame do PDPJ fora do caminho feliz: falha por processo e documento sem conteúdo."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from ...core.failures import COLUNA_MOTIVO_FALHA, EXCECOES_DE_FALHA_POR_LINHA, e_token_invalido, motivo_falha
from ...core.http import RequestFn


def _buscar_conteudo(
    buscar: Callable[..., Any],
    request_fn: RequestFn,
    cnj_limpo: str,
    id_documento: str,
    base_url: str,
) -> tuple[Any, str | None]:
    """Busca texto ou binario; devolve ``(conteudo, None)`` ou ``(None, motivo)``.

    O 401 propaga (ver ``e_token_invalido``). Uma resposta 200 com corpo vazio
    chega como ``""`` ou ``b""`` e não é falha.
    """
    try:
        return buscar(request_fn, cnj_limpo, id_documento, base_url=base_url), None
    except EXCECOES_DE_FALHA_POR_LINHA as exc:
        if e_token_invalido(exc):
            raise
        return None, motivo_falha(exc)


_COLUNAS_CPOPG_VAZIA = (
    "numero_processo",
    "id",
    "sigla_tribunal",
    "segmento_justica",
    "nivel_sigilo",
    "data_atualizacao",
    "detalhes",
)


def _linha_cpopg_vazia(cnj: str, status_consulta: str) -> dict[str, Any]:
    """Linha de ``cpopg`` sem tramitacao: processo ausente ou consulta que falhou."""
    return {"processo": cnj, **dict.fromkeys(_COLUNAS_CPOPG_VAZIA), "status_consulta": status_consulta}


def _linha_processo(cnj: str) -> dict[str, Any]:
    """Linha de falha de movimentos e partes: so o processo, o motivo entra depois."""
    return {"processo": cnj}


def _sem_arquivo(row: dict[str, Any]) -> bool:
    """Diz se a linha declara que o documento não tem arquivo no data lake.

    A API omite ``arquivo`` no documento sem conteúdo e responde 404 ao pedido
    de texto dele. Só a linha com a coluna ``arquivo_id`` (de
    :meth:`PdpjScraper.documentos` ou de ``detalhes`` do :meth:`PdpjScraper.cpopg`)
    diz isso; uma base montada sem a coluna não informa, e o download segue.
    """
    return "arquivo_id" in row and bool(pd.isna(row["arquivo_id"]))


@dataclass(frozen=True)
class _Conteudos:
    """Conteúdos que :meth:`PdpjScraper.download_documents` baixa de cada documento."""

    texto: bool
    binario: bool


def _linha_sem_conteudo(row: dict[str, Any], conteudos: _Conteudos) -> dict[str, Any]:
    """Linha do documento sem arquivo: as colunas pedidas vazias e sem motivo de falha."""
    if conteudos.texto:
        row["texto"] = row["_raw_texto"] = None
    if conteudos.binario:
        row["binario"] = None
    row[COLUNA_MOTIVO_FALHA] = None
    return row


def _ordenar_colunas(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """DataFrame com as colunas das linhas de sucesso primeiro e o motivo por último.

    O pandas ordena as colunas pela chegada, e a linha de falha tem menos
    colunas que a de sucesso: se ela viesse primeiro, as colunas dela
    (``id_documento``, o motivo) passariam na frente das de conteúdo, e a
    ordem dependeria de qual processo falhou. As linhas de sucesso dão a
    ordem, as colunas só da linha de falha vêm depois e o motivo por último.
    """
    df = pd.DataFrame(rows)
    ordem = list(dict.fromkeys(
        coluna
        for row in rows if row[COLUNA_MOTIVO_FALHA] is None
        for coluna in row if coluna != COLUNA_MOTIVO_FALHA
    ))
    ordem += [c for c in df.columns if c not in ordem and c != COLUNA_MOTIVO_FALHA]
    if COLUNA_MOTIVO_FALHA in df.columns:
        ordem.append(COLUNA_MOTIVO_FALHA)
    return df[ordem]


def _linha_documentos(cnj: str) -> dict[str, Any]:
    """Linha de falha de :meth:`PdpjScraper.documentos`.

    Leva ``id_documento`` vazio para que o DataFrame continue aceito por
    ``download_documents`` mesmo quando todos os processos falharam; a linha
    sem id é pulada lá.
    """
    return {"processo": cnj, "id_documento": None}
