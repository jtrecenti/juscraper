"""Casos de TJES no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjes.download import _RESPOSTA, cjsg_download_manager
from juscraper.courts.tjes.schemas import InputCJSGTJES
from tests._conferencia import CasoDeConferencia, casos_json, json_do_sample, responder
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES

_PAGINA_1 = "cjsg/results_normal_page_01.json"


def _baixar(*respostas, paginas):
    inp = InputCJSGTJES(pesquisa="dano moral", paginas=paginas, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    return cjsg_download_manager(inp, request_fn=responder(*respostas), sleep_time=0)


CASOS = (
    *casos_json("tjes", _RESPOSTA, _baixar),
    # O total de páginas é a conta pelo ``total``; o ``total_pages`` do portal, diferente
    # dela (tamanho de página cortado), levanta em vez de parar o download antes do fim.
    CasoDeConferencia(
        "total_pages diferente da conta pelo total",
        json_do_sample("tjes", _PAGINA_1),
        lambda dados: {**dados, "total_pages": dados["total_pages"] * 5},
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
)
