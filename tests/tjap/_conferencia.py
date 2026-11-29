"""Casos de TJAP no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjap.download import cjsg_download_manager
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

CASOS = (
    # Laço próprio, sem total: a conferência reprova a resposta sem ``dados`` nem o envelope de busca vazia.
    CasoDeConferencia(
        "sem dados",
        json_do_sample("tjap", "cjsg/results_normal_page_01.json"),
        sem_chave("dados"),
        lambda r: cjsg_download_manager(
            "dano moral", selecao_de_paginas([1]), request_fn=responder(r), sleep_time=0
        ),
    ),
)
