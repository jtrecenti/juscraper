"""Scraper for the Tribunal de Justiça do Acre (TJAC)."""
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.cposg import EsajCposgScraper


class TJACScraper(EsajCposgScraper, EsajAcordaoScraper):
    """Raspador do Tribunal de Justiça do Acre, na plataforma eSAJ.

    Oferece o ``cjsg``, o ``cpopg`` (com os documentos públicos das
    movimentações por ``download_pecas``; ver :mod:`juscraper.courts._esaj.cpopg`),
    o ``cposg`` (:mod:`juscraper.courts._esaj.cposg`) e o PDF do acórdão pela movimentação do processo
    (``baixar_acordaos_por_processo``). A rota direta do ``cd_acordao`` do cjsg
    pede reCAPTCHA no TJAC (sonda de 2026-11-28); ver
    :mod:`juscraper.courts._esaj.acordao`.
    """

    BASE_URL = "https://esaj.tjac.jus.br/"
    TRIBUNAL_NAME = "TJAC"
    CPOSG_PATH = "cposg5/"
    TIPOS_DOCUMENTO_ACORDAO = frozenset({"Acórdão", "Embargos de Declaração"})
