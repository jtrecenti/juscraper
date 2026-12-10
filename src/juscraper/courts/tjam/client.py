"""Scraper for the Tribunal de Justiça do Amazonas (TJAM)."""
from .._esaj.cpopg import EsajCpopgScraper


class TJAMScraper(EsajCpopgScraper):
    """Raspador do Tribunal de Justiça do Amazonas, na plataforma eSAJ: ``cjsg`` e ``cpopg``.

    O ``cpopg`` e os documentos públicos das movimentações vêm de
    :mod:`juscraper.courts._esaj.cpopg`.
    """

    BASE_URL = "https://consultasaj.tjam.jus.br/"
    TRIBUNAL_NAME = "TJAM"
    # O cjsg do TJAM serve 10 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 10
