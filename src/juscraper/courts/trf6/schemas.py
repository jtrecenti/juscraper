"""Schemas pydantic do ``cpopg`` do TRF6."""
from __future__ import annotations

from datetime import date, datetime

from pydantic import ConfigDict

from ...schemas import CnjInputBase, OutputCnjConsultaBase, RetomadaMixin


class InputCpopgTRF6(CnjInputBase, RetomadaMixin):
    """Filtros de :meth:`TRF6Scraper.cpopg`."""


class OutputCpopgTRF6(OutputCnjConsultaBase):
    """Colunas de :meth:`TRF6Scraper.cpopg`."""

    model_config = ConfigDict(extra="allow")  # as colunas de parse_detail e motivo_falha

    data_autuacao: date | None = None
    data_hora_autuacao: datetime | None = None
