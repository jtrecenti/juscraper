"""Schemas pydantic do TSE: download em lote do inteiro teor.

As consultas de catálogo (``listar_*``) só recebem o ``tribunal`` e ficam sem
schema; ``cjsg`` ainda é stub.
"""
from __future__ import annotations

import numbers
from collections.abc import Mapping
from typing import Annotated, Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from ...schemas.lote import IdsDoLote
from ...schemas.mixins import DiretorioMixin, RetomadaMixin


def _recusa_dos_codigos(valor: object) -> str:
    """A mensagem do ``TypeError`` de ``codigos_decisao`` que não é coleção de códigos."""
    if isinstance(valor, (str, bytes, numbers.Real)):
        return "codigos_decisao deve ser uma coleção de códigos; para um código só, use baixar_inteiro_teor()."
    if isinstance(valor, (Mapping, pd.DataFrame)):
        return (
            f"codigos_decisao deve ser uma coleção de códigos, não {type(valor).__name__}; "
            'para a tabela, passe a coluna dos códigos, como df["codigo_decisao"].'
        )
    return f"codigos_decisao deve ser uma coleção de códigos, não {type(valor).__name__}."


class InputBaixarInteirosTeoresTSE(DiretorioMixin, RetomadaMixin):
    """Assinatura pública de :meth:`~juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores`.

    ``codigos_decisao`` é qualquer coleção de códigos (lista, coluna de
    DataFrame), guardada como lista. Os itens não são conferidos aqui: o
    código inválido, como a célula vazia, vira linha ``entrada_invalida`` no
    retorno, sem erro. Um código solto (texto ou número), a tabela inteira
    ou um dicionário (que se percorreriam pelos nomes das colunas ou pelas
    chaves) e outro valor que não é coleção levantam ``TypeError``. O método
    valida a entrada por este schema antes do primeiro pedido.
    """

    # Fora da busca da pasta de retomada: os códigos entram nela pela impressão das linhas da tabela.
    codigos_decisao: Annotated[
        list[Any],
        # O float de valor inteiro é o código lido de CSV com célula vazia.
        IdsDoLote(
            int | np.integer | float | str,
            recusa=_recusa_dos_codigos,
            id_solto=False,
            recusados=(pd.DataFrame, Mapping, bytes),
        ),
    ] = Field(exclude=True)

    model_config = ConfigDict(extra="forbid")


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
