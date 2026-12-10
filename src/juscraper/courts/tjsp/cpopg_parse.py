"""Caminho antigo do parse do cpopg, que passou para :mod:`juscraper.courts._esaj.cpopg_parse`.

O cpopg é do eSAJ, comum a TJAC, TJAL, TJAM, TJCE e TJSP. Este módulo só
reexporta os nomes públicos, para quem os importava daqui;
``cpopg_parse_manager`` sai com o aviso de ``TJSPScraper.cpopg_parse``, que
a versão da família exige.
"""
from functools import partial

from .._esaj import cpopg_parse as _esaj
from .._esaj.cpopg_parse import cpopg_parse_single, cpopg_parse_single_html, get_cpopg_download_links

cpopg_parse_manager = partial(_esaj.cpopg_parse_manager, metodo="TJSPScraper.cpopg_parse")

__all__ = ["cpopg_parse_manager", "cpopg_parse_single", "cpopg_parse_single_html", "get_cpopg_download_links"]
