"""Backwards-compat shim: real cjsg parsing moved to ``juscraper.courts._esaj.parse`` (refs #84).

Re-exports the names the parser tests import
(``tests/_esaj/test_parse_granular.py``).
"""
from .._esaj.parse import cjsg_n_pags, cjsg_parse_manager
from .._esaj.parse import cjsg_parse_single_page as _cjsg_parse_single_page

__all__ = ["_cjsg_parse_single_page", "cjsg_n_pags", "cjsg_parse_manager"]
