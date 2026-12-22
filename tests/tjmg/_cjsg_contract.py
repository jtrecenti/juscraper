"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import responses

from tests._helpers import load_sample_bytes, query_param_subset_matcher
from tests.tjmg._helpers import SEARCH_URL


def _add_search(sample_path: str, expected_query_subset: dict[str, str]):
    """Search GET; body is shipped as latin-1 bytes.

    The scraper sets ``resp.encoding = 'iso-8859-1'`` before reading ``resp.text``.
    """
    responses.add(
        responses.GET,
        SEARCH_URL,
        body=load_sample_bytes("tjmg", sample_path),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_subset_matcher(expected_query_subset)],
    )
