"""Scraper for the Tribunal de Justiça do Ceará (TJCE)."""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cposg import EsajCposgScraper

if TYPE_CHECKING:
    import requests

    from ._tls import _TJCETLSAdapter
else:
    def __getattr__(nome: str) -> object:
        """Mantém ``_TJCETLSAdapter`` importável daqui sob demanda."""
        if nome == "_TJCETLSAdapter":
            valor = vars(import_module("juscraper.courts.tjce._tls"))[nome]
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


class TJCEScraper(EsajCposgScraper, EsajAcordaoCjsgScraper):
    """TJCE usa o eSAJ com adaptador TLS (SECLEVEL=1).

    Oferece o ``cjsg``, o inteiro teor do acórdão, o ``cpopg``
    (:mod:`juscraper.courts._esaj.cpopg`) e o ``cposg``
    (:mod:`juscraper.courts._esaj.cposg`), em ``cposg5/``, sem login e sem
    captcha (sonda de 2026-12-26).

    O inteiro teor do acórdão sai direto do ``cd_acordao`` do cjsg
    (``cjsg/getArquivo.do``), sem login e sem captcha (sonda de 2026-11); ver
    :mod:`juscraper.courts._esaj.acordao_cjsg`.
    """

    BASE_URL = "https://esaj.tjce.jus.br/"
    TRIBUNAL_NAME = "TJCE"
    CPOSG_PATH = "cposg5/"

    def _configure_session(self, session: requests.Session) -> None:
        adaptador: _TJCETLSAdapter = import_module("juscraper.courts.tjce._tls").adaptador_tls_tjce()
        session.mount("https://", adaptador)
