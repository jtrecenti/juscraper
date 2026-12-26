"""O que outros testes usam de ``test_listar_comunicacoes_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import responses
from responses.matchers import query_param_matcher

from juscraper.aggregators.comunica_cnj.download import BASE_URL
from tests._helpers import load_sample
from tests.fixtures.capture.comunica_cnj import build_params as _params


def _add_page(sample_path: str, status: int = 200, **builder_kwargs) -> None:
    """Mocka uma chamada GET ao endpoint com os parametros gerados pelo builder."""
    params = _params(**builder_kwargs)
    # ``responses.matchers.query_param_matcher`` espera strings — a API
    # recebe ints serializados como strings na URL.
    params_str = {k: str(v) for k, v in params.items()}
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("comunica_cnj", sample_path),
        status=status,
        content_type="application/json",
        match=[query_param_matcher(params_str)],
    )


def _add_corpo(body: str, **builder_kwargs) -> None:
    params = _params(**builder_kwargs)
    responses.add(
        responses.GET,
        BASE_URL,
        body=body,
        status=200,
        content_type="application/json",
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )


def _add_janela(sample: str, inicio: str, fim: str) -> None:
    _add_page(
        f"listar_comunicacoes/{sample}",
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=1000,
        data_disponibilizacao_inicio=inicio,
        data_disponibilizacao_fim=fim,
    )
