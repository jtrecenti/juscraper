"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import json_params_matcher

from juscraper.courts.tjro import download
from juscraper.courts.tjro.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjro.schemas import InputCJSGTJRO
from tests._helpers import load_sample


def _add_page(pesquisa: str, pagina_1based: int, sample_path: str) -> None:
    offset = (pagina_1based - 1) * download.RESULTS_PER_PAGE
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjro", sample_path),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(InputCJSGTJRO(pesquisa=pesquisa), offset=offset))],
    )
