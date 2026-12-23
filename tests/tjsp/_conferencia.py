"""Casos de TJSP no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts._esaj.cjpg_parse import cjpg_n_pags
from juscraper.courts.tjsp.eproc.parse import ler_pagina as ler_pagina_do_eproc
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, texto_do_sample
from tests._esaj.conferencia import caso_da_pagina_cheia, cjsg_contagem_do_tribunal, sem_input_de_total
from tests._helpers import load_sample_bytes

CASOS = (
    CasoDeConferencia(
        "cjsg: sem o input de total, o resumo de resultados e o aviso de busca vazia",
        texto_do_sample("tjsp", "cjsg/results_normal_page_01.html"),
        lambda html: sem_input_de_total(mutacao_que_troca("Resultados", "Itens")(html)),
        cjsg_contagem_do_tribunal("tjsp"),
    ),
    caso_da_pagina_cheia("tjsp"),
    CasoDeConferencia(
        "cjpg: sem o resumo de resultados nem o aviso de busca vazia",
        texto_do_sample("tjsp", "cjpg/results_normal_page_01.html"),
        mutacao_que_troca("Resultados", "Itens"),
        lambda html: cjpg_n_pags(html, tribunal="TJSP"),
    ),
    CasoDeConferencia(
        "eproc: sem o título com o total de documentos",
        lambda: load_sample_bytes("tjsp", "cjsg/eproc_segundo_grau.html"),
        mutacao_que_troca(b"documentos encontrados", b"itens"),
        ler_pagina_do_eproc,
    ),
)
