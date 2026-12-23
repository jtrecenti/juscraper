"""Casos do Falcão no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

import juscraper as jus
from juscraper.aggregators.falcao.client import FalcaoScraper
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave, um_item_a_menos


def _listar_a_pagina_1(pagina_1: dict) -> object:
    """A página 1 pelo laço próprio, com o tamanho de página da captura (5)."""
    scraper = jus.scraper("falcao", sleep_time=0)
    # A resposta do caso no lugar da rede: o ``listar_decisoes`` não recebe ``request_fn``.
    scraper._request_with_retry = responder(pagina_1)  # type: ignore[method-assign]  # noqa: SLF001 - ver acima
    return scraper.listar_decisoes("dano moral", paginas=[1], tamanho_pagina=5)


CASOS = (
    CasoDeConferencia(
        "sem quantidadeTotal",
        json_do_sample("falcao", "pesquisa/acordaos_normal.json"),
        sem_chave("quantidadeTotal"),
        lambda dados: FalcaoScraper._total_da_resposta(dados, 10),  # noqa: SLF001 - contagem do laço próprio
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 5 por página",
        json_do_sample("falcao", "pesquisa/acordaos_normal.json"),
        um_item_a_menos("documentos"),
        _listar_a_pagina_1,
        pagina_cheia=True,
    ),
)
