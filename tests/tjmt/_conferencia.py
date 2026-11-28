"""Casos de TJMT no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

import requests

from juscraper.courts.tjmt.download import PRODUCTION_API_URL, cjsg_download
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave

_PAGINA_1 = "cjsg/results_normal_page_01.json"


def _baixar(*respostas, paginas):
    return cjsg_download(
        "dano moral",
        paginas,
        request_fn=responder(*respostas),
        session=requests.Session(),
        api_config_provider=lambda **_: {"api_url": PRODUCTION_API_URL, "token": "token-falso"},
        sleep_time=0,
    )


def _sem_resultados(dados):
    dados["value"]["resultados"] = []
    return dados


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
        _sem_resultados,
        lambda pagina_2: _baixar(json_do_sample("tjmt", _PAGINA_1)(), pagina_2, paginas=[1, 2]),
    ),
)
