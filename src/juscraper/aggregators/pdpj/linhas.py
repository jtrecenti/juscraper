"""Linhas do DataFrame do PDPJ fora do caminho feliz: falha por processo e documento sem conteúdo.

Só o :mod:`juscraper.aggregators.pdpj.client` as usa; ficam aqui para o cliente
caber no limite de linhas do pylint.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from ...core.celula import celula_vazia, rotulo_da_celula, texto_da_celula
from ...core.failures import COLUNA_MOTIVO_FALHA, linha_com_colunas
from ...core.parse_utils import tabela
from .parse import COLUNAS_DOCUMENTO, COLUNAS_PROCESSO, _document_to_row, _iter_documents


def linha_cpopg_vazia(cnj: str, status_consulta: str) -> dict[str, Any]:
    """Linha de ``cpopg`` sem tramitacao: processo ausente ou consulta que falhou."""
    return linha_com_colunas({"processo": cnj, "status_consulta": status_consulta}, COLUNAS_PROCESSO)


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
    return "arquivo_id" in row and celula_vazia(row["arquivo_id"])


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


def na_ordem_das_colunas(df: pd.DataFrame, colunas: tuple[str, ...]) -> pd.DataFrame:
    """``df`` com as ``colunas`` presentes primeiro, na ordem delas, as demais depois e o motivo por último.

    A ordem de :func:`ordenar_colunas` para a tabela lida da pasta da
    retomada, que junta as tabelas de cada processo na ordem em que as
    colunas aparecem: as ``colunas`` são as da linha de sucesso.
    """
    ordem = [coluna for coluna in colunas if coluna in df.columns]
    ordem += [coluna for coluna in df.columns if coluna not in ordem and coluna != COLUNA_MOTIVO_FALHA]
    if COLUNA_MOTIVO_FALHA in df.columns:
        ordem.append(COLUNA_MOTIVO_FALHA)
    return df[ordem]


def falhas_de_documentos(df: pd.DataFrame) -> list[str]:
    """As entradas do aviso de ``download_documents`` lidas da tabela (a da pasta da retomada).

    A tabela guarda um motivo por documento (o do texto, se ele falhou), e
    não o de cada conteúdo: a entrada sai sem o conteúdo que falhou.
    """
    if df.empty:
        return []
    # O processo lido como em ``_download_document``, para o aviso da pasta ser o da chamada sem ela.
    numeros = df["numero_processo"] if "numero_processo" in df.columns else [None] * len(df)
    processos = [texto_da_celula(numero) or processo for numero, processo in zip(numeros, df["processo"], strict=True)]
    return [
        f"processo {rotulo_da_celula(processo)}, documento {documento}: {motivo}"
        for processo, documento, motivo in zip(
            processos,
            df["id_documento"] if "id_documento" in df.columns else [None] * len(df),
            df[COLUNA_MOTIVO_FALHA],
            strict=True,
        )
        if isinstance(motivo, str)
    ]


def falhas_de_processos(df: pd.DataFrame) -> list[str]:
    """As entradas do aviso das consultas por processo lidas da tabela, com ou sem a pasta da retomada."""
    if df.empty:
        return []
    return [
        f"processo {rotulo_da_celula(processo)}: {motivo}"
        for processo, motivo in zip(df["processo"], df[COLUNA_MOTIVO_FALHA], strict=True)
        if isinstance(motivo, str)
    ]


def documentos_da_base(base_df: pd.DataFrame) -> pd.DataFrame:
    """Aceita tanto o DataFrame de ``PdpjScraper.documentos`` quanto o de ``PdpjScraper.cpopg``.

    No primeiro caso o df ja vem no shape esperado. No segundo, cada
    linha tem ``detalhes['documentos']`` e os ``documentos`` de cada
    item de ``detalhes['tramitacoes']``, que precisamos achatar antes
    de baixar conteudo.
    """
    if "id_documento" in base_df.columns:
        return base_df
    if base_df.empty:
        return pd.DataFrame(columns=list(COLUNAS_DOCUMENTO))
    rows: list[dict[str, Any]] = []
    for _, linha in base_df.iterrows():
        cnj = linha.get("processo")
        detalhes = linha.get("detalhes") or {}
        if not isinstance(detalhes, dict):
            continue
        for document in _iter_documents(detalhes):
            row = _document_to_row(document, cnj, detalhes.get("numeroProcesso"))
            if row is not None:
                rows.append(row)
    return tabela(rows, COLUNAS_DOCUMENTO)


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
