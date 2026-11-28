"""Scraper for the Tribunal de Justiça do Amazonas (TJAM)."""
from .._esaj.base import EsajSearchScraper


class TJAMScraper(EsajSearchScraper):
    """Raspador do Tribunal de Justiça do Amazonas, na plataforma eSAJ; só o ``cjsg`` está implementado."""

    BASE_URL = "https://consultasaj.tjam.jus.br/"
    TRIBUNAL_NAME = "TJAM"
