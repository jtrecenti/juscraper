"""Scraper for the Tribunal de Justiça do Amazonas (TJAM)."""
from dataclasses import replace

from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.base import EsajSearchScraper
from .._esaj.cpopg import EsajCpopgScraper


class TJAMScraper(EsajCpopgScraper, EsajAcordaoScraper):
    """Raspador do Tribunal de Justiça do Amazonas, na plataforma eSAJ.

    Oferece o ``cjsg``, o ``cpopg`` (com os documentos públicos das
    movimentações por ``download_pecas``; ver :mod:`juscraper.courts._esaj.cpopg`)
    e o PDF do acórdão pela movimentação do processo
    (``baixar_acordao_por_processo``). A consulta de 2º grau fica em
    ``cposgcr/``: ``cposg/open.do`` responde 503 e ``cposg5/open.do`` leva ao
    login do portal. A rota direta do ``cd_acordao`` do cjsg pede reCAPTCHA,
    com ou sem ``casChecked`` (sonda de 2026-12-15); ver
    :mod:`juscraper.courts._esaj.acordao`.
    """

    BASE_URL = "https://consultasaj.tjam.jus.br/"
    TRIBUNAL_NAME = "TJAM"
    CPOSG_PATH = "cposgcr/"
    # O cjsg do TJAM serve 10 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 10
    ESCOPO_CJSG = replace(EsajSearchScraper.ESCOPO_CJSG, por_pagina=str(CJSG_RESULTADOS_POR_PAGINA))
