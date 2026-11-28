"""Scraper for the Tribunal de Justiça do Amazonas (TJAM)."""
from .._esaj.base import EsajSearchScraper


class TJAMScraper(EsajSearchScraper):
    """TJAM uses the eSAJ platform; ``cjsg`` is the only endpoint supported."""

    BASE_URL = "https://consultasaj.tjam.jus.br/"
    TRIBUNAL_NAME = "TJAM"
    # O cjsg do TJAM serve 10 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 10
