"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import urlencoded_params_matcher

from juscraper.courts.tjto.download import BASE_URL, TODAS_AS_INSTANCIAS, Escopo, build_cjsg_payload
from juscraper.courts.tjto.schemas import InputCJSGTJTO
from tests._helpers import load_sample


def _add_post(
    query: str, *, start: int, sample_path: str, escopo: Escopo = TODAS_AS_INSTANCIAS, corpo: str | None = None,
    **filtros,
) -> None:
    """Registra o POST da página ``start``; ``corpo`` troca o sample lido de ``sample_path``.

    ``filtros`` são campos de :class:`InputCJSGTJTO`, como ``tipo_documento``.
    """
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjto", sample_path) if corpo is None else corpo,
        status=200,
        content_type="text/html; charset=utf-8",
        match=[
            urlencoded_params_matcher(
                build_cjsg_payload(InputCJSGTJTO(pesquisa=query, **filtros), start=start, escopo=escopo),
                allow_blank=True,
            )
        ],
    )
