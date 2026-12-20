"""Pydantic schemas for the JusBR aggregator.

Wired em :mod:`juscraper.aggregators.jusbr.client`: ``auth``, ``auth_govbr``,
``cpopg`` e ``download_documents`` validam a entrada pelo schema (atributos
``INPUT_*`` de :class:`JusbrScraper`).
"""
from __future__ import annotations

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from ...schemas import CnjInputBase, RetomadaMixin
from .._pdpj_sso.schemas import InputAuthGovbrBase


class InputAuthJusBR(BaseModel):
    """Accepted input for :meth:`JusbrScraper.auth`.

    Recebe o JWT ja obtido fora da biblioteca (por exemplo, do devtools
    do navegador logado no PJe). O client decodifica sem verificar
    assinatura so para validar o formato e detectar tokens expirados.
    """

    token: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputAuthGovbrJusBR(InputAuthGovbrBase):
    """Input aceito por :meth:`JusbrScraper.auth_govbr`; campos em :class:`InputAuthGovbrBase`."""


class InputCPOPGJusBR(CnjInputBase, RetomadaMixin):
    """Accepted input for :meth:`JusbrScraper.cpopg`.

    Consulta processual unificada via PDPJ-CNJ. Aceita um CNJ ou uma
    lista (herdado de :class:`CnjInputBase`); os digitos sao normalizados
    por :func:`juscraper.utils.cnj.clean_cnj` antes da chamada a API.
    """


class OutputCPOPGJusBR(BaseModel):
    """Colunas observaveis em uma linha do DataFrame de :meth:`JusbrScraper.cpopg`.

    ``processo`` (canonico do projeto — ver ``docs/_dev/schemas.md`` > **Nomes e tipos canônicos**)
    e a coluna pivot que aparece em todo row, tanto no happy path quanto
    nos fallbacks de CNJ invalido / nao encontrado / erro de detalhes. O
    JusBR retorna uma estrutura rica do PDPJ-CNJ com dezenas de campos
    por processo; a coluna pivot e suficiente como contrato minimo e o
    restante flui via ``extra='allow'`` (incluindo ``processo_pesquisado``,
    que existe historicamente em rows de fallback como sinonimo de
    ``processo``). É ``None`` na linha ``entrada_invalida`` da célula vazia.
    """

    processo: str | None

    model_config = ConfigDict(extra="allow")


class InputDownloadDocumentsJusBR(RetomadaMixin):
    """Accepted input for :meth:`JusbrScraper.download_documents`.

    ``base_df`` aceita somente :class:`pandas.DataFrame`. O limite por
    processo aceita zero, que produz um resultado vazio sem fazer downloads.
    """

    base_df: pd.DataFrame
    max_docs_per_process: int | None = Field(default=None, ge=0)

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputDownloadDocumentsJusBR(BaseModel):
    """Colunas observaveis em uma linha do DataFrame de :meth:`JusbrScraper.download_documents`.

    Cada linha representa um documento de um processo. ``numero_processo``
    e a coluna pivot que liga de volta ao DataFrame de processos; demais
    metadados do documento (id, tipo, data, URL) fluem via ``extra='allow'``.
    """

    numero_processo: str

    model_config = ConfigDict(extra="allow")
