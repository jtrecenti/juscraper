"""Schemas pydantic do ``cpopg`` da consulta pública JSF do PJe (TRF5 e TJPE)."""
from __future__ import annotations

from pydantic import ConfigDict

from ...schemas import CnjInputBase, DownloadPecasMixin, OutputCnjConsultaBase, RetomadaMixin


class InputCpopgTRF(CnjInputBase, DownloadPecasMixin, RetomadaMixin):
    """Entrada aceita pelo ``cpopg`` do TRF5 e do TJPE."""


class OutputCpopgTRF(OutputCnjConsultaBase):
    """Uma linha do DataFrame do ``cpopg`` do TRF5 e do TJPE.

    As colunas do detalhe (:func:`juscraper.courts._trf.parse.parse_detail`),
    ``motivo_falha`` e, com ``download_pecas=True``, ``pecas`` e
    ``pecas_falhas`` entram por ``extra='allow'``.
    """

    model_config = ConfigDict(extra="allow")
