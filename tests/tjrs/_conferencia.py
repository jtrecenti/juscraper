"""Casos de TJRS no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjrs.download import cjsg_download_manager
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"
_PAGINA_2 = "cjsg/results_normal_page_02.json"


def _baixar(*respostas, paginas):
    return cjsg_download_manager("dano moral", paginas, request_fn=responder(*respostas), sleep_time=0)


CASOS = (
    CasoDeConferencia(
        "sem response.numFound",
        json_do_sample("tjrs", _PAGINA_1),
        sem_chave("response", "numFound"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem a lista response.docs",
        json_do_sample("tjrs", _PAGINA_2),
        sem_chave("response", "docs"),
        lambda pagina_2: _baixar(json_do_sample("tjrs", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
)
