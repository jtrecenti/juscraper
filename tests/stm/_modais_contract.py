"""O que outros testes usam de ``test_modais_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stm.download import build_modal_params
from juscraper.courts.stm.modais import MODAL_URL
from tests._helpers import load_sample_bytes

ID = "fde435a51e657229ddd7f670b2a704e3"  # o acórdão de cjsg/single_page.html


def registrar_modal(
    id_documento: str,
    tipo: str,
    sample: str | None = None,
    *,
    content_type: str = "text/html; charset=UTF-8",
    **kwargs,
) -> None:
    if sample is not None:
        kwargs["body"] = load_sample_bytes("stm", f"modais/{sample}")
    responses.add(
        responses.GET,
        MODAL_URL,
        content_type=content_type,
        match=[query_param_matcher(build_modal_params("jurisprudencia", id_documento, tipo))],
        **kwargs,
    )
