"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import json_params_matcher

from tests._helpers import load_sample

BASE = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"

#: Decisões por página nos samples; o padrão do raspador é maior, e a busca que os usa tem de pedir este.
TAMANHO_DOS_SAMPLES = 10

CJSG_MIN_COLUMNS = {"processo", "ementa", "relator", "orgao_julgador", "data_julgamento", "data_publicacao"}


def _payload(  # noqa: PLR0913 - assinatura de um parâmetro por campo do payload
    pesquisa: str,
    pagina: int,
    *,
    sinonimos: bool = True,
    espelho: bool = True,
    inteiro_teor: bool = False,
    tamanho_pagina: int = TAMANHO_DOS_SAMPLES,
    termos_acessorios: list | None = None,
) -> dict:
    return {
        "query": pesquisa,
        "termosAcessorios": list(termos_acessorios) if termos_acessorios else [],
        # ``pagina`` é a página 1-based de ``cjsg``; a API conta a partir de 0.
        "pagina": pagina - 1,
        "tamanho": tamanho_pagina,
        "sinonimos": sinonimos,
        "espelho": espelho,
        "inteiroTeor": inteiro_teor,
        "retornaInteiroTeor": True,
        "retornaTotalizacao": True,
    }


def _add_page(pesquisa: str, pagina: int, sample_path: str, *, status: int = 200, **kwargs) -> None:
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjdft", sample_path) if status == 200 else "",
        status=status,
        content_type="application/json",
        match=[json_params_matcher(_payload(pesquisa, pagina, **kwargs))],
    )
