"""Schemas pydantic do agregador JusBR.

Ligados em :mod:`juscraper.aggregators.jusbr.client`: ``auth``, ``auth_govbr``,
``cpopg`` e ``download_documents`` validam a entrada pelo schema (atributos
``INPUT_*`` de :class:`JusbrScraper`).
"""
from __future__ import annotations

from pydantic import Field

from ...schemas import CnjInputBase, EntradaEstrita, RetomadaMixin, SaidaAberta, TabelaDeEntrada
from .._pdpj_sso.schemas import InputAuthGovbrBase


class InputAuthJusBR(EntradaEstrita):
    """Filtros de :meth:`JusbrScraper.auth`."""

    token: str


class InputAuthGovbrJusBR(InputAuthGovbrBase):
    """Filtros de :meth:`JusbrScraper.auth_govbr`; campos em :class:`InputAuthGovbrBase`."""


class InputCPOPGJusBR(CnjInputBase, RetomadaMixin):
    """Filtros de :meth:`JusbrScraper.cpopg`."""


class OutputCPOPGJusBR(SaidaAberta):
    """Colunas de :meth:`JusbrScraper.cpopg`."""

    processo: str | None  # None na linha entrada_invalida da célula vazia

    # Os campos do PDPJ-CNJ passam como vieram.


class InputDownloadDocumentsJusBR(RetomadaMixin):
    """Filtros de :meth:`JusbrScraper.download_documents`."""

    base_df: TabelaDeEntrada
    max_docs_per_process: int | None = Field(default=None, ge=0)
    with_binary: bool = Field(
        default=False,
        description="``True`` baixa também o arquivo original de cada peça (em geral, o PDF), em bytes, na coluna "
        "``_raw_binary_api``: um pedido a mais por documento. O texto não depende dele.",
    )


class OutputDownloadDocumentsJusBR(SaidaAberta):
    """Colunas de :meth:`JusbrScraper.download_documents`."""

    processo: str  # o ``numeroProcesso`` da linha de ``base_df``, no formato CNJ
