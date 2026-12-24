"""Raspador do Tribunal Regional Federal da 5ª Região (TRF5).

Consulta pública do PJe em ``pje1g.trf5.jus.br/pjeconsulta/``, na família
:mod:`juscraper.courts._trf`. O formulário traz o reCAPTCHA, mas não o exige.
"""
from __future__ import annotations

from .._trf.base import TRFConsultaScraper


class TRF5Scraper(TRFConsultaScraper):
    """Raspador do TRF5: consulta pública do PJe (1º grau)."""

    BASE_URL = "https://pje1g.trf5.jus.br/pjeconsulta/"
    TRIBUNAL_NAME = "TRF5"
