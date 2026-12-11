"""Scraper for the Tribunal de Justiça de Alagoas (TJAL)."""
from .._esaj.cpopg import EsajCpopgScraper


class TJALScraper(EsajCpopgScraper):
    """Raspador do Tribunal de Justiça de Alagoas, na plataforma eSAJ: ``cjsg`` e ``cpopg``.

    O ``cpopg`` e os documentos públicos das movimentações vêm de
    :mod:`juscraper.courts._esaj.cpopg`.
    """

    BASE_URL = "https://www2.tjal.jus.br/"
    TRIBUNAL_NAME = "TJAL"
