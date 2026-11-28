"""Casos de TJBA no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from functools import partial

from juscraper.courts.tjba.download import cjsg_download
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"
_PAGINA_2 = "cjsg/results_normal_page_02.json"


def _baixar(*respostas, paginas, auto_chunk=False):
    return cjsg_download("dano moral", paginas, auto_chunk=auto_chunk, request_fn=responder(*respostas), sleep_time=0)


def _dividida_em_duas_paginas(pagina_2):
    """A busca dividida por data (``BuscaComTeto``) de 20 decisões: a página 1 real, com o total trocado, e a 2."""
    pagina_1 = json_do_sample("tjba", _PAGINA_1)()
    pagina_1["data"]["filter"].update(itemCount=20, pageCount=2)
    return _baixar(pagina_1, pagina_2, paginas=None, auto_chunk=True)


def _com_page_count_quintuplicado(dados):
    """O ``pageCount`` que o portal declararia se cortasse o tamanho de página pedido."""
    dados["data"]["filter"]["pageCount"] *= 5
    return dados


CASOS = (
    CasoDeConferencia(
        "sem itemCount",
        json_do_sample("tjba", _PAGINA_1),
        sem_chave("data", "filter", "itemCount"),
        partial(_baixar, paginas=[1]),
    ),
    CasoDeConferencia(
        "pageCount diferente da conta pelo itemCount",
        json_do_sample("tjba", _PAGINA_1),
        _com_page_count_quintuplicado,
        partial(_baixar, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem a lista de decisões",
        json_do_sample("tjba", _PAGINA_2),
        sem_chave("data", "filter", "decisoes"),
        lambda pagina_2: _baixar(json_do_sample("tjba", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "divisão por data: sem itemCount",
        json_do_sample("tjba", "cjsg/no_results.json"),
        sem_chave("data", "filter", "itemCount"),
        partial(_baixar, paginas=None, auto_chunk=True),
    ),
    CasoDeConferencia(
        "divisão por data: página 2 sem a lista de decisões",
        json_do_sample("tjba", _PAGINA_2),
        sem_chave("data", "filter", "decisoes"),
        _dividida_em_duas_paginas,
    ),
)
