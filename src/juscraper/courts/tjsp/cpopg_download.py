"""Caminho antigo do download do cpopg, que passou para :mod:`juscraper.courts._esaj.cpopg_download`.

O cpopg é do eSAJ, comum a TJAC, TJAL, TJAM, TJCE e TJSP. Este módulo só
reexporta os nomes públicos, para quem os importava daqui; as duas funções de
download saem com ``tribunal="TJSP"``, que a versão da família exige.
"""
from functools import partial

from .._esaj import cpopg_download as _esaj
from .._esaj.cpopg_download import PASTA_DOCUMENTOS, caminho_do_documento, links_da_busca, logger

cpopg_download_html = partial(_esaj.cpopg_download_html, tribunal="TJSP")
cpopg_download_html_single = partial(_esaj.cpopg_download_html_single, tribunal="TJSP")

__all__ = [
    "PASTA_DOCUMENTOS",
    "caminho_do_documento",
    "cpopg_download_html",
    "cpopg_download_html_single",
    "links_da_busca",
    "logger",
]
