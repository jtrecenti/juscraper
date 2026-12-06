"""Casos de STM no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from typing import Any

from juscraper.courts.stm.download import cjsg_contagem, cjsg_download_manager
from juscraper.courts.stm.listar_processos_download import processos_contagem, processos_download_manager
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import CasoDeConferencia, responder, texto_do_sample, trocar, trocar_o_ultimo

CASOS: tuple[CasoDeConferencia, ...] = (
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

# Busca de processos (``listar_processos``): o mesmo contador e o mesmo aviso
# de busca vazia, com páginas de 200 processos.
_AER_FISICO: dict[str, Any] = {"orgao": "1ª AUDITORIA(AER) DA 1ª CJM", "meio": "FÍSICO"}
CASOS += (
    CasoDeConferencia(
        "processos: sem o contador de documentos",
        texto_do_sample("stm", "processos/results_normal_page_01.html"),
        trocar('class="row message"', 'class="row"'),
        processos_contagem,
    ),
    CasoDeConferencia(
        "processos: página 2 sem processos",
        texto_do_sample("stm", "processos/results_normal_page_02.html"),
        trocar('<div class="row-title">Capa do Processo</div>', '<div class="row-title">Outra</div>'),
        lambda pagina_2: processos_download_manager(
            "",
            selecao_de_paginas([1, 2]),
            request_fn=responder(texto_do_sample("stm", "processos/results_normal_page_01.html")(), pagina_2),
            sleep_time=0,
            **_AER_FISICO,
        ),
    ),
    CasoDeConferencia(
        "processos: página 1 com um processo a menos que os 200 por página",
        texto_do_sample("stm", "processos/results_normal_page_01.html"),
        trocar_o_ultimo('<div class="row-title">Capa do Processo</div>', '<div class="row-title">Outra</div>'),
        lambda pagina_1: processos_download_manager(
            "", selecao_de_paginas([1]), request_fn=responder(pagina_1), sleep_time=0, **_AER_FISICO
        ),
        pagina_cheia=True,
    ),
)
