"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import urlencoded_params_matcher

from juscraper.courts._eproc.enderecos import endereco_da_pagina
from juscraper.courts.tjsc.download import CONTROLADOR_URL, build_cjsg_form_body
from juscraper.courts.tjsc.schemas import InputCJSGTJSC
from tests._helpers import load_sample_bytes

SEARCH_URL = endereco_da_pagina(CONTROLADOR_URL, 1)
AJAX_URL = endereco_da_pagina(CONTROLADOR_URL, 2)


def _add_page(pesquisa: str, pagina: int, sample_path: str) -> None:
    """A página 1 vai ao formulário (``SEARCH_URL``); as seguintes, ao AJAX."""
    responses.add(
        responses.POST,
        SEARCH_URL if pagina == 1 else AJAX_URL,
        body=load_sample_bytes("tjsc", sample_path),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[
            urlencoded_params_matcher(
                build_cjsg_form_body(InputCJSGTJSC(pesquisa=pesquisa), page=pagina), allow_blank=True
            )
        ],
    )
