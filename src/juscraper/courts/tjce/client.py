"""Scraper for the Tribunal de Justiça do Ceará (TJCE)."""
import ssl

import requests
from urllib3.util.ssl_ import create_urllib3_context

from ...core.tls import ContextoTLSAdapter
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cpopg import EsajCpopgScraper


class _TJCETLSAdapter(ContextoTLSAdapter):
    """TJCE requires TLS SECLEVEL=1 due to its server configuration."""

    def contexto_ssl(self) -> ssl.SSLContext:
        """Contexto com ``SECLEVEL=1``."""
        ctx = create_urllib3_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        return ctx


class TJCEScraper(EsajCpopgScraper, EsajAcordaoCjsgScraper):
    """TJCE usa o eSAJ com adaptador TLS (SECLEVEL=1).

    Oferece o ``cjsg``, o inteiro teor do acórdão e o ``cpopg``
    (:mod:`juscraper.courts._esaj.cpopg`).

    O inteiro teor do acórdão sai direto do ``cd_acordao`` do cjsg
    (``cjsg/getArquivo.do``), sem login e sem captcha (sonda de 2026-11); ver
    :mod:`juscraper.courts._esaj.acordao_cjsg`.
    """

    BASE_URL = "https://esaj.tjce.jus.br/"
    TRIBUNAL_NAME = "TJCE"

    def _configure_session(self, session: requests.Session) -> None:
        session.mount("https://", _TJCETLSAdapter())
