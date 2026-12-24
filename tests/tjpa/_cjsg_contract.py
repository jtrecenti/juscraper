"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import json_params_matcher

from juscraper.courts.tjpa.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from tests._helpers import load_sample


def _add_page(pesquisa: str, pagina_1based: int, sample_path: str) -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjpa", sample_path),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(build_cjsg_payload(InputCJSGTJPA(pesquisa=pesquisa), pagina_0based=pagina_1based - 1))
        ],
    )
