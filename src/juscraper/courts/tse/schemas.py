"""Schemas pydantic do TSE: download em lote do inteiro teor.

As consultas de catálogo (``listar_*``) só recebem o ``tribunal`` e ficam sem
schema; ``cjsg`` ainda é stub.
"""
from __future__ import annotations

import numbers
from typing import Annotated, Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from ...schemas.lote import NAO_SAO_COLECAO, IdsDoLote, Recusa
from ...schemas.mixins import DiretorioMixin, RetomadaMixin


def _dica_do_codigo_solto(valor: object) -> str:
    """A dica do código solto (texto, bytes ou número), que tem método próprio."""
    solto = isinstance(valor, (str, numbers.Real, *NAO_SAO_COLECAO))  # a tabela e o dicionário têm a dica da coluna
    return "; para um código só, use baixar_inteiro_teor()" if solto else ""


class InputBaixarInteirosTeoresTSE(DiretorioMixin, RetomadaMixin):
    """Assinatura pública de :meth:`~juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores`.

    ``codigos_decisao`` é qualquer coleção de códigos (lista, coluna de
    DataFrame), guardada como lista. Os itens não são conferidos aqui: o
    código inválido, como a célula vazia, vira linha ``entrada_invalida`` no
    retorno, sem erro. Um código solto (texto, bytes ou número), a
    tabela inteira ou um dicionário (que se percorreriam pelos nomes das
    colunas ou pelas chaves) e outro valor que não é coleção levantam
    ``TypeError``. O método
    valida a entrada por este schema antes do primeiro pedido.
    """

    # Fora da busca da pasta de retomada: os códigos entram nela pela impressão das linhas da tabela.
    codigos_decisao: Annotated[
        list[Any],
        # O float de valor inteiro é o código lido de CSV com célula vazia.
        IdsDoLote(
            int | np.integer | float | str,
            recusa=Recusa(
                "codigos_decisao deve ser uma coleção de códigos",
                coluna="codigo_decisao",
                dica=_dica_do_codigo_solto,
            ),
            id_solto=False,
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
