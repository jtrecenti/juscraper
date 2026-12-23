"""Casos do ComunicaCNJ no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from typing import Any

import juscraper as jus
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave, um_item_a_menos

_PAGINA_1 = json_do_sample("comunica_cnj", "listar_comunicacoes/results_normal_page_01.json")


def _listar(*respostas: Any, paginas: list[int]) -> object:
    scraper = jus.scraper("comunica_cnj", sleep_time=0)
    # As respostas do caso no lugar da rede: o ``listar_comunicacoes`` não recebe ``request_fn``.
    scraper._request_with_retry = responder(*respostas)  # type: ignore[method-assign]  # noqa: SLF001 - ver acima
    return scraper.listar_comunicacoes(pesquisa="resolucao", paginas=paginas, itens_por_pagina=10)


CASOS = (
    CasoDeConferencia(
        "sem count",
        _PAGINA_1,
        sem_chave("count"),
        lambda pagina_1: _listar(pagina_1, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem a lista items",
        json_do_sample("comunica_cnj", "listar_comunicacoes/results_normal_page_02.json"),
        sem_chave("items"),
        lambda pagina_2: _listar(_PAGINA_1(), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "página 1 com um item a menos que os 10 por página",
        _PAGINA_1,
        um_item_a_menos("items"),
        lambda pagina_1: _listar(pagina_1, paginas=[1]),
        pagina_cheia=True,
    ),
)
