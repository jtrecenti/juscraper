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
    """Parâmetros de :meth:`JusbrScraper.auth`."""

    token: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputAuthGovbrJusBR(InputAuthGovbrBase):
    """Parâmetros de :meth:`JusbrScraper.auth_govbr`; campos em :class:`InputAuthGovbrBase`."""


class InputCPOPGJusBR(CnjInputBase, RetomadaMixin):
    """Filtros de :meth:`JusbrScraper.cpopg`."""


class OutputCPOPGJusBR(BaseModel):
    """Colunas de :meth:`JusbrScraper.cpopg`."""

    processo: str | None  # None na linha entrada_invalida da célula vazia

    model_config = ConfigDict(extra="allow")  # os campos do PDPJ-CNJ passam como vieram


class InputDownloadDocumentsJusBR(RetomadaMixin):
    """Parâmetros de :meth:`JusbrScraper.download_documents`."""

    base_df: pd.DataFrame
    max_docs_per_process: int | None = Field(default=None, ge=0)

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputDownloadDocumentsJusBR(BaseModel):
    """Colunas de :meth:`JusbrScraper.download_documents`."""

    numero_processo: str

    model_config = ConfigDict(extra="allow")
