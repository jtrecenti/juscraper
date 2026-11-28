"""Casos de TJRO no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from functools import partial

from juscraper.courts.tjro.download import cjsg_download_manager
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"
_PAGINA_2 = "cjsg/results_normal_page_02.json"


def _baixar(*respostas, paginas, auto_chunk=False):
    return cjsg_download_manager(
        "dano moral", paginas, request_fn=responder(*respostas), sleep_time=0, auto_chunk=auto_chunk
    )


def _dividida_em_duas_paginas(pagina_2):
    """A busca dividida por data (``BuscaComTeto``) de 20 decisões: a página 1 real, com o total trocado, e a 2."""
    pagina_1 = json_do_sample("tjro", _PAGINA_1)()
    pagina_1["hits"]["total"]["value"] = 20
    return _baixar(pagina_1, pagina_2, paginas=None, auto_chunk=True)


CASOS = (
    CasoDeConferencia(
        "sem hits.total",
        json_do_sample("tjro", _PAGINA_1),
        sem_chave("hits", "total"),
        partial(_baixar, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem a lista hits.hits",
        json_do_sample("tjro", _PAGINA_2),
        sem_chave("hits", "hits"),
        lambda pagina_2: _baixar(json_do_sample("tjro", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "divisão por data: sem hits.total",
        json_do_sample("tjro", "cjsg/no_results.json"),
        sem_chave("hits", "total"),
        partial(_baixar, paginas=None, auto_chunk=True),
    ),
    CasoDeConferencia(
        "divisão por data: página 2 sem a lista hits.hits",
        json_do_sample("tjro", _PAGINA_2),
        sem_chave("hits", "hits"),
        _dividida_em_duas_paginas,
    ),
)
