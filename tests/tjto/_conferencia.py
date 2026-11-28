"""Casos de TJTO no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjto.download import cjsg_download_manager
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import CasoDeConferencia, responder, texto_do_sample, trocar


def _baixar(*respostas, paginas):
    return cjsg_download_manager(
        "alimentos avoengos", selecao_de_paginas(paginas), request_fn=responder(*respostas), sleep_time=0
    )


_PAGINA_1 = texto_do_sample("tjto", "cjsg/results_normal_page_01.html")

CASOS = (
    # Busca de página única: sem a contagem da aba, não há o "(N resultados)" da paginação.
    CasoDeConferencia(
        "sem a contagem da aba",
        texto_do_sample("tjto", "cjsg/single_page.html"),
        trocar('class="num_minuta"', 'class="outra"'),
        lambda html: _baixar(html, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem o painel de documentos",
        texto_do_sample("tjto", "cjsg/results_normal_page_02.html"),
        trocar("panel-document", "outro-painel"),
        lambda html: _baixar(_PAGINA_1(), html, paginas=[1, 2]),
    ),
)
