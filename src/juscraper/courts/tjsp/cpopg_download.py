"""Caminho antigo do download do cpopg, que passou para :mod:`juscraper.courts._esaj.cpopg_download`.

O cpopg é do eSAJ, comum a TJAC, TJAL, TJAM, TJCE e TJSP. Este módulo só
reexporta os nomes públicos, para quem os importava daqui; as duas funções de
download recebem o raspador do tribunal, que dá a sessão, a raiz do eSAJ e a sigla.
"""
from .._esaj.cpopg_download import (
    PASTA_DOCUMENTOS,
    DownloadDoCpopg,
    caminho_do_documento,
    cpopg_download_html,
    cpopg_download_html_single,
    links_da_busca,
    logger,
)

__all__ = [
    "PASTA_DOCUMENTOS",
    "DownloadDoCpopg",
    "caminho_do_documento",
    "cpopg_download_html",
    "cpopg_download_html_single",
    "links_da_busca",
    "logger",
]
