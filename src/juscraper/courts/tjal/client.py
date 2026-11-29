"""Scraper for the Tribunal de Justiça de Alagoas (TJAL)."""
from .._esaj.base import EsajSearchScraper


class TJALScraper(EsajSearchScraper):
    """Raspador do Tribunal de Justiça de Alagoas, na plataforma eSAJ; só o ``cjsg`` está implementado."""

    BASE_URL = "https://www2.tjal.jus.br/"
    TRIBUNAL_NAME = "TJAL"
