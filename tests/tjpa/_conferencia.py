"""Casos de TJPA no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpa.download import _RESPOSTA, cjsg_download_manager
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from tests._conferencia import CasoDeConferencia, casos_json, json_do_sample, responder

_PAGINA_1 = "cjsg/results_normal_page_01.json"


def _baixar(*respostas, paginas):
    return cjsg_download_manager(
        InputCJSGTJPA(pesquisa="dano moral", paginas=paginas), request_fn=responder(*respostas), sleep_time=0
    )


CASOS = (
    *casos_json("tjpa", _RESPOSTA, _baixar),
    CasoDeConferencia(
        "data.totalPages diferente da conta pelo totalElements",
        json_do_sample("tjpa", _PAGINA_1),
        lambda dados: {**dados, "data": {**dados["data"], "totalPages": dados["data"]["totalPages"] * 5}},
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
)
