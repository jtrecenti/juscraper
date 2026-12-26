"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses

from tests._helpers import corpo_form_exato_matcher, load_sample_bytes
from tests.fixtures.capture._util import make_tjsp_cjsg_body

BASE = "https://esaj.tjsp.jus.br/cjsg"


def _add_post(pesquisa: str) -> None:
    responses.add(
        responses.POST,
        f"{BASE}/resultadoCompleta.do",
        body=load_sample_bytes("tjsp", "cjsg/post_initial.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[corpo_form_exato_matcher(make_tjsp_cjsg_body(pesquisa))],
    )
