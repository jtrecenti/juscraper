"""Casos de STM no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.stm.download import cjsg_contagem, cjsg_download_manager
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import CasoDeConferencia, responder, texto_do_sample, trocar, trocar_o_ultimo

CASOS = (
    CasoDeConferencia(
        "sem o contador de documentos",
        texto_do_sample("stm", "cjsg/results_normal_page_01.html"),
        trocar('class="row message"', 'class="row"'),
        cjsg_contagem,
    ),
    CasoDeConferencia(
        "página 2 sem documentos",
        texto_do_sample("stm", "cjsg/results_normal_page_02.html"),
        trocar('data-id="numero_processo"', 'data-id="outro"'),
        lambda pagina_2: cjsg_download_manager(
            '"corrupção ativa"',
            selecao_de_paginas([1, 2]),
            request_fn=responder(texto_do_sample("stm", "cjsg/results_normal_page_01.html")(), pagina_2),
            sleep_time=0,
        ),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 100 por página",
        texto_do_sample("stm", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo('data-id="numero_processo"', 'data-id="outro"'),
        lambda pagina_1: cjsg_download_manager(
            '"corrupção ativa"', selecao_de_paginas([1]), request_fn=responder(pagina_1), sleep_time=0
        ),
        pagina_cheia=True,
    ),
)
