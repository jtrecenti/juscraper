"""Schemas pydantic do agregador JusBR (atributos ``INPUT_*`` de :class:`JusbrScraper`)."""
from __future__ import annotations

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from ...schemas import CnjInputBase, RetomadaMixin
from .._pdpj_sso.schemas import InputAuthGovbrBase


class InputAuthJusBR(BaseModel):
    """Entrada aceita por :meth:`JusbrScraper.auth`: o JWT já obtido fora da biblioteca."""

    token: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputAuthGovbrJusBR(InputAuthGovbrBase):
    """Entrada aceita por :meth:`JusbrScraper.auth_govbr`; campos em :class:`InputAuthGovbrBase`."""


class InputCPOPGJusBR(CnjInputBase, RetomadaMixin):
    """Entrada aceita por :meth:`JusbrScraper.cpopg`: um CNJ ou uma lista, normalizados por ``clean_cnj``."""


class OutputCPOPGJusBR(BaseModel):
    """Colunas garantidas em uma linha do DataFrame de :meth:`JusbrScraper.cpopg`.

    ``processo`` aparece em toda linha, inclusive nas de falha; é ``None`` na linha
    ``entrada_invalida`` da célula vazia. Os demais campos do PDPJ-CNJ entram por
    ``extra='allow'``.
    """

    processo: str | None

    model_config = ConfigDict(extra="allow")


class InputDownloadDocumentsJusBR(RetomadaMixin):
    """Entrada aceita por :meth:`JusbrScraper.download_documents`; limite zero devolve resultado vazio."""

    base_df: pd.DataFrame
    max_docs_per_process: int | None = Field(default=None, ge=0)

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputDownloadDocumentsJusBR(BaseModel):
    """Colunas garantidas em uma linha (um documento) do DataFrame de :meth:`JusbrScraper.download_documents`.

    ``numero_processo`` liga a linha ao DataFrame de processos; os demais metadados
    entram por ``extra='allow'``.
    """

    numero_processo: str

    model_config = ConfigDict(extra="allow")
