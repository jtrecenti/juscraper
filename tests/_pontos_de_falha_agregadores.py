"""Harnesses da matriz de falhas: os agregadores (CNJ, DataJud, JusBR e PDPJ).

Padrão em ``tests/_pontos_de_falha_core.py``: cada entrada de :data:`PONTOS`
é ``"<módulo>:<função qualificada>"`` de um ``except`` que classifica e um
:class:`~tests._amostras_de_falha.Ponto`. O harness injeta a amostra no
pedido interno (``_request_with_retry``, ``_buscar``, ``ler_pagina``,
``coletar``) e só observa; o esperado sai de ``tests._amostras_de_falha`` ou
das derivadas abaixo, que só leem ``destino_da_falha`` e ``repetir_resolve``.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.aggregators.datajud import client as datajud_client
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.aggregators.pdpj.download import paginar_pesquisa, pesquisa_sem_registro
from tests._amostras_de_falha import (
    ENCERRA,
    LINHA,
    Ponto,
    esperado_na_pagina,
    esperado_no_lote,
    esperado_sem_encerramento,
    levantar,
    sem_espera_nem_aviso,
    sobe_ou,
)
from tests._helpers import jwt_de_teste, load_sample, resposta_falsa
from tests.pdpj._raspador import OUTRO as _OUTRO
from tests.pdpj._raspador import PROC as _PROC
from tests.pdpj._raspador import _mk_scraper


def _resposta(url: str, corpo: str | bytes, content_type: str = "application/json") -> requests.Response:
    return resposta_falsa(corpo, headers={"Content-Type": content_type}, url=url, encoding="utf-8")


def _detalhar_ato(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois atos; o pedido do 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    cnj = jus.scraper("cnj", sleep_time=0)
    pedidos: list[str] = []

    def pedir(_metodo: str, url: str, **_kwargs: Any) -> requests.Response:
        pedidos.append(url)
        if len(pedidos) == 1:
            raise exc
        return _resposta(url, load_sample("cnj", "detalhar_atos/7250.html"), "text/html")

    monkeypatch.setattr(cnj, "_request_with_retry", pedir)
    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: cnj.detalhar_atos(["110", "7250"]))
    return subiu or (LINHA if len(pedidos) == 2 else ENCERRA)


# ---------------------------------------------------------------------------
# DataJud
# ---------------------------------------------------------------------------

_CNJ_TJAC = "0000001-23.2024.8.01.0001"
_CNJ_TJAL = "0000001-23.2024.8.02.0001"
_CONTAGEM = {"hits": {"total": {"value": 3, "relation": "eq"}}}


def _datajud() -> DatajudScraper:
    return DatajudScraper(sleep_time=0.0)


def _contar_processos(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois tribunais; a contagem do 1º levanta ``exc``. O pedido ao 2º diz se o laço seguiu."""
    scraper = _datajud()
    pedidos: list[str] = []

    def buscar(alias: str, _payload: dict[str, Any]) -> dict[str, Any]:
        pedidos.append(alias)
        if alias.endswith("tjac"):
            raise exc
        return _CONTAGEM

    monkeypatch.setattr(scraper, "_buscar", buscar)
    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: scraper.contar_processos(numero_processo=[_CNJ_TJAC, _CNJ_TJAL]))
    return subiu or (LINHA if len(pedidos) == 2 else ENCERRA)


def _buscar_pedaco(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    scraper = _datajud()
    monkeypatch.setattr(scraper, "_buscar", levantar(exc))
    buscar_pedaco = scraper._buscar_pedaco  # noqa: SLF001 - o ponto da matriz é o método interno
    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: buscar_pedaco("api_publica_tjac", {}, lambda: "página 2"))
    return subiu or LINHA


def _parse_pagina(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(datajud_client, "parse_datajud_api_response", levantar(exc))
    parse_pagina = datajud_client._parse_pagina  # noqa: SLF001 - o ponto da matriz é a função interna
    subiu = sobe_ou(exc, lambda: parse_pagina({}, mostrar_movs=False, diagnostico="página 2"))
    return subiu or LINHA


# ---------------------------------------------------------------------------
# JusBR
# ---------------------------------------------------------------------------

_JUSBR_CNJ_1 = "00000000000000000000"
_JUSBR_CNJ_2 = "11111111111111111111"


def _jusbr_tentar(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """``cpopg`` de dois CNJs; a listagem do 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    scraper = jus.scraper("jusbr", sleep_time=0.0)
    scraper.auth(jwt_de_teste())
    pedidos: list[str] = []

    def pedir(_metodo: str, url: str, **_kwargs: Any) -> requests.Response:
        pedidos.append(url)
        if _JUSBR_CNJ_1 in url:
            raise exc
        return _resposta(url, '{"content": []}')

    monkeypatch.setattr(scraper, "_request_with_retry", pedir)
    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: scraper.cpopg([_JUSBR_CNJ_1, _JUSBR_CNJ_2]))
    return subiu or (LINHA if any(_JUSBR_CNJ_2 in url for url in pedidos) else ENCERRA)


# ---------------------------------------------------------------------------
# PDPJ
# ---------------------------------------------------------------------------

def _lote_pdpj(
    exc: BaseException,
    monkeypatch: pytest.MonkeyPatch,
    responder: Callable[[str], requests.Response],
    chamar: Callable[[Any], object],
) -> str:
    """O primeiro processo levanta a amostra. O pedido do segundo diz se o lote seguiu."""
    scraper = _mk_scraper()
    pedidos: list[str] = []

    def pedir(_metodo: str, url: str, **_kwargs: Any) -> requests.Response:
        pedidos.append(url)
        if _PROC in url:
            raise exc
        return responder(url)

    monkeypatch.setattr(scraper, "_request_with_retry", pedir)
    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: chamar(scraper))
    return subiu or (LINHA if any(_OUTRO in url for url in pedidos) else ENCERRA)


def _pdpj_consultar_processo(
    exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    def responder(url: str) -> requests.Response:
        return _resposta(url, load_sample("pdpj", "cpopg/processo_encontrado.json"))

    return _lote_pdpj(exc, monkeypatch, responder, lambda scraper: scraper.cpopg([_PROC, _OUTRO]))


def _pdpj_buscar_conteudo(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    def responder(url: str) -> requests.Response:
        return _resposta(url, "texto", content_type="text/plain")

    docs = pd.DataFrame([
        {"processo": _PROC, "numero_processo": _PROC, "id_documento": "doc-a"},
        {"processo": _OUTRO, "numero_processo": _OUTRO, "id_documento": "doc-b"},
    ])
    return _lote_pdpj(exc, monkeypatch, responder, lambda scraper: scraper.download_documents(docs))


def _paginar_pesquisa(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """A página 1 traz uma linha e o cursor; a 2 levanta ``exc``."""

    def ler_pagina(_cursor: list[Any] | None, pagina: int) -> tuple[list[dict[str, Any]], list[Any], int]:
        if pagina == 1:
            return [{"numeroProcesso": _PROC}], [1, "a"], 10
        raise exc

    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: paginar_pesquisa(ler_pagina, None))
    return subiu or LINHA


def _pesquisa_sem_registro(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    with sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: pesquisa_sem_registro(levantar(exc), _PROC))
    return subiu or LINHA


PONTOS: dict[str, Ponto] = {
    "aggregators/datajud/client.py:DatajudScraper._contar_alias": Ponto(esperado_no_lote, _contar_processos),
    "aggregators/datajud/client.py:DatajudScraper._buscar_pedaco": Ponto(esperado_na_pagina, _buscar_pedaco),
    "aggregators/datajud/client.py:_parse_pagina": Ponto(esperado_na_pagina, _parse_pagina),
    "aggregators/cnj/client.py:CNJScraper._detalhar_ato": Ponto(esperado_no_lote, _detalhar_ato),
    "aggregators/jusbr/client.py:_tentar": Ponto(esperado_no_lote, _jusbr_tentar),
    "aggregators/pdpj/client.py:PdpjScraper._consultar_processo": Ponto(esperado_no_lote, _pdpj_consultar_processo),
    "aggregators/pdpj/download.py:buscar_conteudo": Ponto(esperado_no_lote, _pdpj_buscar_conteudo),
    "aggregators/pdpj/download.py:paginar_pesquisa": Ponto(esperado_na_pagina, _paginar_pesquisa),
    "aggregators/pdpj/download.py:pesquisa_sem_registro": Ponto(esperado_sem_encerramento, _pesquisa_sem_registro),
}
