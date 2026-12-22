"""O que outros testes usam de ``test_cpopg_familia_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import responses
from responses.matchers import query_param_matcher

from juscraper.courts._esaj.base import EsajSearchScraper
from tests._helpers import classe_da_sigla, load_sample_bytes
from tests.fixtures.capture import tjac, tjal, tjam, tjce
from tests.fixtures.capture._esaj_cpopg import parametros_da_busca

CNJS = {modulo.__name__.rsplit(".", 1)[1]: modulo.CPOPG_CNJ for modulo in (tjac, tjal, tjam, tjce)}


_HTML = "text/html;charset=UTF-8"


def base_url(sigla: str) -> str:
    classe: type[EsajSearchScraper] = classe_da_sigla(sigla)
    return classe.BASE_URL


def registrar_busca(sigla: str, cnj: str, sample: str = "cpopg/search.html") -> None:
    """``search.do`` de ``cnj`` respondendo com ``sample``, com os parâmetros que o raspador manda."""
    responses.add(
        responses.GET,
        f"{base_url(sigla)}cpopg/search.do",
        body=load_sample_bytes(sigla, sample),
        content_type=_HTML,
        match=[query_param_matcher(parametros_da_busca(cnj))],
    )
