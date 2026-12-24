"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import json_params_matcher

from juscraper.courts.tjpb.download import SEARCH_URL, build_cjsg_payload
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from tests._helpers import load_sample


def _add_post(pesquisa: str, page: int, sample_path: str) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpb", sample_path),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(
                build_cjsg_payload(InputCJSGTJPB(pesquisa=pesquisa), page=page),
            )
        ],
    )
