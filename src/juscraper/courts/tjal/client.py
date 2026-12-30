"""Scraper for the Tribunal de Justiça de Alagoas (TJAL)."""
from datetime import date

from ...common.lacunas import LacunaDaBusca
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.cposg import EsajCposgScraper


class TJALScraper(EsajCposgScraper, EsajAcordaoScraper):
    """Raspador do Tribunal de Justiça de Alagoas, na plataforma eSAJ.

    Oferece o ``cjsg``, o ``cpopg`` (com os documentos públicos das
    movimentações por ``download_pecas``; ver :mod:`juscraper.courts._esaj.cpopg`),
    o ``cposg`` (:mod:`juscraper.courts._esaj.cposg`) e o PDF do acórdão pela movimentação do processo
    (``baixar_acordao_por_processo``). A consulta de 2º grau fica em
    ``cposg5/``: ``cposg/open.do`` serve o "Portal de Serviços", sem a
    consulta, e a rota direta do ``cd_acordao`` do cjsg pede reCAPTCHA (sonda
    de 2026-12-11); ver :mod:`juscraper.courts._esaj.acordao`.
    """

    BASE_URL = "https://www2.tjal.jus.br/"
    TRIBUNAL_NAME = "TJAL"
    CPOSG_PATH = "cposg5/"
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2026, 9, 30),
            fim=None,
            medida_em=date(2026, 12, 29),
            texto="não havia acórdão com a palavra 'recurso' julgado de outubro de 2026 em diante; em novembro de "
            "2025, eram 9.031 acórdãos ao todo. A última publicação era de 29/09/2026",
            data="publicacao",
        ),
    )
