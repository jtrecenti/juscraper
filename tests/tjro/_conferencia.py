"""Casos de TJRO no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from functools import partial

from juscraper.courts.tjro.download import _RESPOSTA, cjsg_download_manager
from juscraper.courts.tjro.schemas import InputCJSGTJRO
from tests._conferencia import CasoDeConferencia, casos_json, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"
_PAGINA_2 = "cjsg/results_normal_page_02.json"


def _baixar(*respostas, paginas, auto_chunk=False):
    inp = InputCJSGTJRO(pesquisa="dano moral", paginas=paginas, auto_chunk=auto_chunk)
    return cjsg_download_manager(inp, request_fn=responder(*respostas), sleep_time=0)


def _dividida_em_duas_paginas(pagina_2):
    """A busca dividida por data (``BuscaComTeto``) de 20 decisões: a página 1 real, com o total trocado, e a 2."""
    pagina_1 = json_do_sample("tjro", _PAGINA_1)()
    pagina_1["hits"]["total"]["value"] = 20
    return _baixar(pagina_1, pagina_2, paginas=None, auto_chunk=True)


CASOS = (
    *casos_json("tjro", _RESPOSTA, _baixar),
    CasoDeConferencia(
        "divisão por data: sem hits.total",
        json_do_sample("tjro", "cjsg/no_results.json"),
        sem_chave("hits", "total"),
        partial(_baixar, paginas=None, auto_chunk=True),
    ),
    CasoDeConferencia(
        "divisão por data: página 2 sem a lista hits.hits",
        json_do_sample("tjro", _PAGINA_2),
        sem_chave(*_RESPOSTA.itens),
        _dividida_em_duas_paginas,
    ),
)
