"""Caminho antigo do parse do cpopg, que passou para :mod:`juscraper.courts._esaj.cpopg_parse`.

O cpopg é do eSAJ, comum a TJAC, TJAL, TJAM, TJCE e TJSP. Este módulo só
reexporta os nomes públicos, para quem os importava daqui;
``cpopg_parse_manager`` mantém a assinatura antiga, com o aviso de
``TJSPScraper.cpopg_parse`` por padrão, que a versão da família exige.
"""
import pandas as pd

from .._esaj import cpopg_parse as _esaj
from .._esaj.cpopg_parse import (
    arquivos_candidatos,
    cpopg_parse_single,
    cpopg_parse_single_html,
    get_cpopg_download_links,
    ordenar_basicos,
    tabelas_do_processo,
    tabelas_vazias,
)


def cpopg_parse_manager(
    path: str, metodo: str = "TJSPScraper.cpopg_parse", pedidos: list | None = None,
) -> dict[str, pd.DataFrame]:
    """:func:`juscraper.courts._esaj.cpopg_parse.cpopg_parse_manager`, com o ``metodo`` do TJSP por padrão."""
    return _esaj.cpopg_parse_manager(path, metodo, pedidos)


__all__ = [
    "arquivos_candidatos",
    "cpopg_parse_manager",
    "cpopg_parse_single",
    "cpopg_parse_single_html",
    "get_cpopg_download_links",
    "ordenar_basicos",
    "tabelas_do_processo",
    "tabelas_vazias",
]
