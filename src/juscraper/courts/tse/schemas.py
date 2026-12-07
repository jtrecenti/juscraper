"""Schemas pydantic do TSE: download em lote do inteiro teor.

As consultas de catálogo (``listar_*``) só recebem o ``tribunal`` e ficam sem
schema; ``cjsg`` ainda é stub.
"""
from __future__ import annotations

import numbers
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from ...schemas.mixins import RetomadaMixin


class InputBaixarInteirosTeoresTSE(RetomadaMixin):
    """Assinatura pública de :meth:`~juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores`.

    ``codigos_decisao`` é qualquer coleção de códigos (lista, coluna de
    DataFrame), guardada como lista. Os itens não são conferidos aqui: o
    código inválido, como a célula vazia, vira linha ``entrada_invalida`` no
    retorno, sem erro. Um código solto (texto ou número) no lugar da coleção
    levanta ``TypeError``, como no método. O schema documenta a assinatura pública; o
    client o valida só com ``retomada``, para a busca da pasta.
    """

    codigos_decisao: list[Any]
    diretorio: str | Path | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("codigos_decisao", mode="before")
    @classmethod
    def _colecao(cls, valor: object) -> object:
        if isinstance(valor, (str, bytes, numbers.Real)):
            raise TypeError(
                "codigos_decisao deve ser uma coleção de códigos; para um código só, use baixar_inteiro_teor()."
            )
        if isinstance(valor, Iterable):
            return list(valor)
        return valor


class OutputBaixarInteirosTeoresTSE(BaseModel):
    """Colunas de :meth:`~juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores`, uma linha por código.

    ``codigo_decisao`` sai como veio na entrada (inteiro, texto, ``float``
    inteiro de coluna lida de CSV, ou ``None``/``NaN`` da célula vazia, que sai
    ``entrada_invalida``); ``caminho_inteiro_teor`` é ``None`` na falha, e
    ``motivo_falha`` é ``None`` no sucesso.
    """

    codigo_decisao: Any
    caminho_inteiro_teor: str | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
