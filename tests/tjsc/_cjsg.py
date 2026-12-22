"""Registro do ``cjsg`` do TJSC usado por mais de um arquivo de teste."""
from __future__ import annotations

import responses
from responses.matchers import urlencoded_params_matcher

from juscraper.courts.tjsc.download import build_cjsg_form_body, cjsg_url_for_page
from juscraper.courts.tjsc.schemas import InputCJSGTJSC
from tests._helpers import load_sample_bytes


def add_page(pesquisa: str, pagina: int, sample_path: str) -> None:
    """Registra o POST da ``pagina`` da busca por ``pesquisa``, respondido com o sample."""
    responses.add(
        responses.POST,
        cjsg_url_for_page(pagina),
        body=load_sample_bytes("tjsc", sample_path),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[urlencoded_params_matcher(
            build_cjsg_form_body(InputCJSGTJSC(pesquisa=pesquisa), page=pagina), allow_blank=True
        )],
    )
