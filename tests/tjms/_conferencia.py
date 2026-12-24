"""Casos de TJMS no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts._esaj.cjpg_parse import cjpg_n_pags
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, texto_do_sample
from tests._esaj.conferencia import caso_da_pagina_cheia, cjsg_contagem_do_tribunal, sem_input_de_total

CASOS = (
    CasoDeConferencia(
        "cjsg: sem o input de total, o resumo de resultados e o aviso de busca vazia",
        texto_do_sample("tjms", "cjsg/results_normal_page_01.html"),
        lambda html: sem_input_de_total(mutacao_que_troca("Resultados", "Itens")(html)),
        cjsg_contagem_do_tribunal("tjms"),
    ),
    caso_da_pagina_cheia("tjms"),
    CasoDeConferencia(
        "cjpg: sem o resumo de resultados nem o aviso de busca vazia",
        texto_do_sample("tjms", "cjpg/results_normal_page_01.html"),
        mutacao_que_troca("Resultados", "Itens"),
        lambda html: cjpg_n_pags(html, tribunal="TJMS"),
    ),
)
