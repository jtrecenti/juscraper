"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import responses

from tests._helpers import load_sample, urlencoded_body_subset_matcher
from tests.tjrr._helpers import INDEX_URL


def _add_post_initial(sample_path: str):
    """Initial form POST that returns the first page inline as HTML."""
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", sample_path),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[
            urlencoded_body_subset_matcher(
                {
                    "menuinicial": "menuinicial",
                }
            )
        ],
    )
