"""Casos de TJDFT no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjdft.download import cjsg_download
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"
_PAGINA_2 = "cjsg/results_normal_page_02.json"


def _baixar(*respostas, paginas):
    return cjsg_download("dano moral", paginas, request_fn=responder(*respostas))


CASOS = (
    CasoDeConferencia(
        "sem hits.value",
        json_do_sample("tjdft", _PAGINA_1),
        sem_chave("hits", "value"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem a lista registros",
        json_do_sample("tjdft", _PAGINA_2),
        sem_chave("registros",),
        lambda pagina_2: _baixar(json_do_sample("tjdft", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
)
