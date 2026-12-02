"""Casos de TJMT no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

import requests

from juscraper.courts.tjmt.download import PRODUCTION_API_URL, cjsg_download, montar_busca
from juscraper.courts.tjmt.schemas import InputCJSGTJMT
from tests._conferencia import CasoDeConferencia, json_do_sample, lista_vazia, responder, sem_chave, um_item_a_menos

_PAGINA_1 = "cjsg/results_normal_page_01.json"


def _baixar(*respostas, paginas, quantidade=1):
    # Os samples da busca foram capturados com quantidade=1, salvo o da janela de publicação, com 20
    # (tests/fixtures/capture/tjmt.py).
    inp = InputCJSGTJMT(pesquisa="dano moral", paginas=paginas, tamanho_pagina=quantidade)
    busca = montar_busca(
        inp,
        request_fn=responder(*respostas),
        session=requests.Session(),
        api_config_provider=lambda **_: {"api_url": PRODUCTION_API_URL, "token": "token-falso"},
        sleep_time=0,
    )
    return cjsg_download(inp, busca)


CASOS = (
    # ``_validate_response`` já recusava a resposta sem a contagem, com o erro próprio
    # ``TJMTResponseError`` (``ValueError``), anterior à regra.
    CasoDeConferencia(
        "sem countAcordaoDocumento",
        json_do_sample("tjmt", _PAGINA_1),
        sem_chave("value", "countAcordaoDocumento"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
        erro=ValueError,
    ),
    # A página 2 é outra resposta real (o TJMT não tem sample de página 2).
    CasoDeConferencia(
        "página 2 sem resultados",
        json_do_sample("tjmt", "cjsg/single_page.json"),
        lista_vazia("value", "resultados"),
        lambda pagina_2: _baixar(json_do_sample("tjmt", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
    # Com 1 por página, a página 1 com um item a menos fica vazia, a conferência que já existia.
    CasoDeConferencia(
        "página 1 com um resultado a menos que os 20 por página",
        json_do_sample("tjmt", "cjsg/janela_publicacao.json"),
        um_item_a_menos("value", "resultados"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1], quantidade=20),
        pagina_cheia=True,
    ),
)
