"""Scraper for the Tribunal de Justiça de Mato Grosso do Sul (TJMS)."""
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cjpg import EsajCjpgScraper


# O cjpg e a rota do acórdão são bases da família, e a base delas soma o mixin das listagens dos popups;
# a soma passa de ``max-parents`` sem ser hierarquia funda, como no TJSP.
class TJMSScraper(EsajCjpgScraper, EsajAcordaoCjsgScraper):  # pylint: disable=too-many-ancestors
    """TJMS no eSAJ: ``cjsg``, ``cjpg``, o PDF do acórdão (``baixar_acordao``) e o da sentença (``baixar_sentenca``)."""

    BASE_URL = "https://esaj.tjms.jus.br/"
    TRIBUNAL_NAME = "TJMS"
    # O cjsg do TJMS serve 100 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 100
