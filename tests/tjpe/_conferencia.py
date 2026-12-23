"""Casos de TJPE no gate de comportamento da conferência de páginas (``tests/_conferencia.py``).

A contagem do TJPE vem no cabeçalho ``X-Total-Count``, e não no corpo: os
casos levam o sample inteiro (cabeçalho e corpo, :mod:`tests.tjpe._helpers`)
e respondem com os dois.
"""
from __future__ import annotations

from typing import Any

from juscraper.courts.tjpe.download import cjsg_download
from juscraper.courts.tjpe.schemas import InputCJSGTJPE
from tests._conferencia import CasoDeConferencia, lista_vazia, responder, resposta_do_portal, sem_chave, um_item_a_menos
from tests.tjpe._helpers import sample


def _baixar(*amostras: dict[str, Any], paginas: list[int]) -> object:
    inp = InputCJSGTJPE(pesquisa="dano moral", paginas=paginas)
    respostas = [resposta_do_portal(dados["corpo"], dados["cabecalhos"]) for dados in amostras]
    return cjsg_download(inp, request_fn=responder(*respostas), sleep_time=0)


CASOS = (
    CasoDeConferencia(
        "sem o cabeçalho X-Total-Count",
        lambda: sample("results_normal_page_01"),
        sem_chave("cabecalhos", "X-Total-Count"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem decisões",
        lambda: sample("results_normal_page_02"),
        lista_vazia("corpo"),
        lambda pagina_2: _baixar(sample("results_normal_page_01"), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "página 1 com uma decisão a menos que as 100 da página",
        lambda: sample("results_normal_page_01"),
        um_item_a_menos("corpo"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
        pagina_cheia=True,
    ),
)
