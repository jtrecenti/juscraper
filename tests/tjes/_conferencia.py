"""Casos de TJES no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjes.download import cjsg_download
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"
_PAGINA_2 = "cjsg/results_normal_page_02.json"


def _baixar(*respostas, paginas):
    return cjsg_download("dano moral", paginas, request_fn=responder(*respostas), sleep_time=0)


CASOS = (
    CasoDeConferencia(
        "sem total",
        json_do_sample("tjes", _PAGINA_1),
        sem_chave("total",),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem a lista docs",
        json_do_sample("tjes", _PAGINA_2),
        sem_chave("docs",),
        lambda pagina_2: _baixar(json_do_sample("tjes", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
    # O total de páginas é a conta pelo ``total``; o ``total_pages`` do portal, diferente
    # dela (tamanho de página cortado), levanta em vez de parar o download antes do fim.
    CasoDeConferencia(
        "total_pages diferente da conta pelo total",
        json_do_sample("tjes", _PAGINA_1),
        lambda dados: {**dados, "total_pages": dados["total_pages"] * 5},
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
)
