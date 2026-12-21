"""Schemas pydantic do ``cpopg`` do TRF6."""
from __future__ import annotations

from pydantic import ConfigDict

from ...schemas import CnjInputBase, OutputCnjConsultaBase, RetomadaMixin


class InputCpopgTRF6(CnjInputBase, RetomadaMixin):
    """Entrada aceita por :meth:`TRF6Scraper.cpopg`."""


class OutputCpopgTRF6(OutputCnjConsultaBase):
    """Uma linha do DataFrame de :meth:`TRF6Scraper.cpopg`.

    As colunas do detalhe (:func:`juscraper.courts.trf6.parse.parse_detail`)
    e ``motivo_falha`` entram por ``extra='allow'``.
    """

    model_config = ConfigDict(extra="allow")
