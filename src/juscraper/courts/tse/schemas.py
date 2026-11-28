"""Schemas pydantic do TSE: download em lote do inteiro teor.

As consultas de catálogo (``listar_*``) só recebem o ``tribunal`` e ficam sem
schema; ``cjsg`` ainda é stub.
"""
from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict


class InputBaixarInteirosTeoresTSE(BaseModel):
    """Assinatura pública de :meth:`~juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores`.

    O schema documenta a assinatura pública e ainda não está wired no client.
    """

    codigos_decisao: Iterable[int | str]
    diretorio: str | None = None

    model_config = ConfigDict(extra="forbid")


class OutputBaixarInteirosTeoresTSE(BaseModel):
    """Colunas de :meth:`~juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores`, uma linha por código.

    ``codigo_decisao`` sai como veio na entrada; ``caminho_inteiro_teor`` é
    ``None`` na falha, e ``motivo_falha`` é ``None`` no sucesso.
    """

    codigo_decisao: int | str
    caminho_inteiro_teor: str | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
