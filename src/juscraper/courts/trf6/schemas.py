"""Schemas pydantic do ``cpopg`` do TRF6."""
from __future__ import annotations

from datetime import date, datetime

from ...schemas import CnjInputBase, OutputCnjConsultaBase, RetomadaMixin


class InputCpopgTRF6(CnjInputBase, RetomadaMixin):
    """Filtros de :meth:`TRF6Scraper.cpopg`."""


class OutputCpopgTRF6(OutputCnjConsultaBase):
    """Colunas de :meth:`TRF6Scraper.cpopg`."""

    data_autuacao: date | None = None
    data_hora_autuacao: datetime | None = None
