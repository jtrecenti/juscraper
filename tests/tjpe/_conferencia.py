"""Casos de TJPE no gate de comportamento da conferência de páginas (``tests/_conferencia.py``).

A contagem do TJPE vem no cabeçalho ``X-Total-Count``, e não no corpo: os
casos levam o sample inteiro (cabeçalho e corpo, :mod:`tests.tjpe._helpers`)
e respondem com os dois.
"""
from __future__ import annotations

from typing import Any, cast

from juscraper.core.http import RequestFn
from juscraper.courts.tjpe.download import cjsg_download
from juscraper.courts.tjpe.schemas import InputCJSGTJPE
from tests._conferencia import CasoDeConferencia, RespostaFalsa
from tests.tjpe._helpers import sample, total


def _responder(*amostras: dict[str, Any]) -> RequestFn:
    """Um ``request_fn`` que responde com cada amostra em ordem, com o cabeçalho dela."""
    fila = list(amostras)

    def request_fn(_metodo: str, _url: str, **_kwargs: Any) -> RespostaFalsa:
        dados = fila.pop(0)
        resposta = RespostaFalsa(dados["corpo"])
        resposta.headers = dict(dados["cabecalhos"])
        return resposta

    return cast("RequestFn", request_fn)


def _baixar(*amostras: dict[str, Any], paginas: list[int]) -> object:
    inp = InputCJSGTJPE(pesquisa="dano moral", paginas=paginas)
    return cjsg_download(inp, request_fn=_responder(*amostras), sleep_time=0)


def _sem_a_ultima(dados: dict[str, Any]) -> dict[str, Any]:
    return {**dados, "corpo": dados["corpo"][:-1]}


CASOS = (
    CasoDeConferencia(
        "sem o cabeçalho X-Total-Count",
        lambda: sample("results_normal_page_01"),
        lambda dados: total(dados, None),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem decisões",
        lambda: sample("results_normal_page_02"),
        lambda dados: {**dados, "corpo": []},
        lambda pagina_2: _baixar(sample("results_normal_page_01"), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "página 1 com uma decisão a menos que as 100 da página",
        lambda: sample("results_normal_page_01"),
        _sem_a_ultima,
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
        pagina_cheia=True,
    ),
)
