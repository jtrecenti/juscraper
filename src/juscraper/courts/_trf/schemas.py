"""Schemas pydantic do ``cpopg`` da consulta pública JSF do PJe (TRF5 e TJPE)."""
from __future__ import annotations

from pydantic import ConfigDict

from ...schemas import CnjInputBase, DownloadPecasMixin, OutputCnjConsultaBase, RetomadaMixin


class InputCpopgTRF(CnjInputBase, DownloadPecasMixin, RetomadaMixin):
    """Filtros de :meth:`TRF5Scraper.cpopg` e :meth:`TJPEScraper.cpopg`."""


class OutputCpopgTRF(OutputCnjConsultaBase):
    """Colunas de :meth:`TRFConsultaScraper.cpopg`, no TRF5 e no TJPE."""

    # Entram aqui as colunas de parse_detail, motivo_falha e, com download_pecas, pecas e pecas_falhas.
    model_config = ConfigDict(extra="allow")
