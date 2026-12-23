"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._helpers import load_sample

CJSG_MIN_COLUMNS = {"processo", "tipo", "classe", "assunto", "data_publicacao", "ementa"}


def _add_page(
    pesquisa: str, pagina: int, sample_path: str, *, content_type: str = "text/html; charset=utf-8"
) -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", sample_path),
        status=200,
        content_type=content_type,
        match=[query_param_matcher(build_cjsg_params(InputCJSGTJPI(pesquisa=pesquisa), page=pagina))],
    )
