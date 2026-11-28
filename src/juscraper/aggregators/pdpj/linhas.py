"""Linhas do DataFrame do PDPJ fora do caminho feliz: falha por processo e documento sem conteúdo.

Só o :mod:`juscraper.aggregators.pdpj.client` as usa; ficam aqui para o cliente
caber no limite de linhas do pylint.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from ...core.failures import COLUNA_MOTIVO_FALHA
from .parse import COLUNAS_PROCESSO


def linha_cpopg_vazia(cnj: str, status_consulta: str) -> dict[str, Any]:
    """Linha de ``cpopg`` sem tramitacao: processo ausente ou consulta que falhou."""
    return {**dict.fromkeys(COLUNAS_PROCESSO), "processo": cnj, "status_consulta": status_consulta}


def tabela(rows: list[dict[str, Any]], colunas: Iterable[str]) -> pd.DataFrame:
    """DataFrame das linhas; sem linha, vazio com ``colunas``, as da linha montada."""
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=list(colunas))


def linha_processo(cnj: str) -> dict[str, Any]:
    """Linha de falha de movimentos e partes: so o processo, o motivo entra depois."""
    return {"processo": cnj}


def sem_arquivo(row: dict[str, Any]) -> bool:
    """Diz se a linha declara que o documento não tem arquivo no data lake.

    A API omite ``arquivo`` no documento sem conteúdo e responde 404 ao pedido
    de texto dele. Só a linha com a coluna ``arquivo_id`` (de
    :meth:`PdpjScraper.documentos` ou de ``detalhes`` do :meth:`PdpjScraper.cpopg`)
    diz isso; uma base montada sem a coluna não informa, e o download segue.
    """
    return "arquivo_id" in row and bool(pd.isna(row["arquivo_id"]))


@dataclass(frozen=True)
class Conteudos:
    """Conteúdos que :meth:`PdpjScraper.download_documents` baixa de cada documento."""

    texto: bool
    binario: bool


def linha_sem_conteudo(row: dict[str, Any], conteudos: Conteudos) -> dict[str, Any]:
    """Linha do documento sem arquivo: as colunas pedidas vazias e sem motivo de falha."""
    if conteudos.texto:
        row["texto"] = row["_raw_texto"] = None
    if conteudos.binario:
        row["binario"] = None
    row[COLUNA_MOTIVO_FALHA] = None
    return row


def ordenar_colunas(rows: list[dict[str, Any]], colunas: tuple[str, ...]) -> pd.DataFrame:
    """DataFrame com as colunas das linhas de sucesso primeiro e o motivo por último.

    O pandas ordena as colunas pela chegada, e a linha de falha tem menos
    colunas que a de sucesso: se ela viesse primeiro, as colunas dela
    (``id_documento``, o motivo) passariam na frente das de conteúdo, e a
    ordem dependeria de qual processo falhou. As linhas de sucesso dão a
    ordem, as colunas só da linha de falha vêm depois e o motivo por último.
    Sem linha, saem ``colunas`` e o motivo, as da linha de sucesso.
    """
    if not rows:
        return pd.DataFrame(columns=[*colunas, COLUNA_MOTIVO_FALHA])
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


def linha_documentos(cnj: str) -> dict[str, Any]:
    """Linha de falha de :meth:`PdpjScraper.documentos`.

    Leva ``id_documento`` vazio para que o DataFrame continue aceito por
    ``download_documents`` mesmo quando todos os processos falharam; a linha
    sem id é pulada lá.
    """
    return {"processo": cnj, "id_documento": None}


def colunas_download(colunas_base: Iterable[str], conteudos: Conteudos) -> list[str]:
    """Colunas de :meth:`PdpjScraper.download_documents` sem documento baixado.

    São as da linha com documento: as da base, os conteúdos pedidos e o motivo,
    na ordem de :func:`linha_sem_conteudo`.
    """
    return list(linha_sem_conteudo(dict.fromkeys(colunas_base), conteudos))
