"""Harnesses da matriz de falhas: os agregadores (DataJud, Falcão, JusBR e PDPJ).

Padrão em ``tests/_pontos_de_falha_core.py``: cada entrada de :data:`PONTOS`
é ``"<módulo>:<função qualificada>"`` de um ``except`` que classifica e um
:class:`~tests._amostras_de_falha.Ponto`. O harness injeta a amostra no
pedido interno (``_request_with_retry``, ``_buscar``, ``ler_pagina``,
``coletar``) e só observa; o esperado sai de ``tests._amostras_de_falha`` ou
das derivadas abaixo, que só leem ``destino_da_falha`` e ``repetir_resolve``.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn

import jwt
import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.aggregators.datajud import client as datajud_client
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.aggregators.falcao._checkpoint import coletar_na_pasta_antiga
from juscraper.aggregators.falcao.schemas import InputListarDecisoesFalcao
from juscraper.aggregators.pdpj.download import paginar_pesquisa, pesquisa_sem_registro
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import notas_do_erro
from tests._amostras_de_falha import (
    ENCERRA,
    JUNTA,
    LINHA,
    NOTA,
    SEM_NOTA,
    Ponto,
    esperado_na_nota,
    esperado_na_pagina,
    esperado_no_lote,
    esperado_sem_encerramento,
    sobe_ou,
)
from tests._helpers import load_sample


def esperado_na_pasta_antiga(exc: BaseException) -> str:
    """A pasta antiga do Falcão: o ``ColetaParcialError`` de dentro é juntado; as demais seguem a nota."""
    if isinstance(exc, ColetaParcialError):
        return JUNTA
    return esperado_na_nota(exc)


@contextmanager
def _sem_espera_nem_aviso(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr("time.sleep", lambda *_: None)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _resposta(url: str, corpo: str | bytes, content_type: str = "application/json") -> requests.Response:
    resposta = requests.Response()
    resposta.status_code = 200
    resposta._content = corpo.encode() if isinstance(corpo, str) else corpo  # noqa: SLF001 - resposta montada à mão
    resposta.headers["Content-Type"] = content_type
    resposta.encoding = "utf-8"
    resposta.url = url
    return resposta


# ---------------------------------------------------------------------------
# DataJud
# ---------------------------------------------------------------------------

_CNJ_TJAC = "0000001-23.2024.8.01.0001"
_CNJ_TJAL = "0000001-23.2024.8.02.0001"
_CONTAGEM = {"hits": {"total": {"value": 3, "relation": "eq"}}}


def _datajud() -> DatajudScraper:
    return DatajudScraper(verbose=0, sleep_time=0.0)


def _contar_processos(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois tribunais; a contagem do 1º levanta ``exc``. O pedido ao 2º diz se o laço seguiu."""
    scraper = _datajud()
    pedidos: list[str] = []

    def buscar(alias: str, _payload: dict[str, Any]) -> dict[str, Any]:
        pedidos.append(alias)
        if alias.endswith("tjac"):
            raise exc
        return _CONTAGEM

    monkeypatch.setattr(scraper, "_buscar", buscar)
    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: scraper.contar_processos(numero_processo=[_CNJ_TJAC, _CNJ_TJAL]))
    return subiu or (LINHA if len(pedidos) == 2 else ENCERRA)


def _buscar_pedaco(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    scraper = _datajud()

    def buscar(_alias: str, _payload: dict[str, Any]) -> dict[str, Any]:
        raise exc

    monkeypatch.setattr(scraper, "_buscar", buscar)
    buscar_pedaco = scraper._buscar_pedaco  # noqa: SLF001 - o ponto da matriz é o método interno
    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: buscar_pedaco("api_publica_tjac", {}, lambda: "página 2"))
    return subiu or LINHA


def _parse_pagina(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    def parse(*_args: Any, **_kwargs: Any) -> pd.DataFrame:
        raise exc

    monkeypatch.setattr(datajud_client, "parse_datajud_api_response", parse)
    parse_pagina = datajud_client._parse_pagina  # noqa: SLF001 - o ponto da matriz é a função interna
    subiu = sobe_ou(exc, lambda: parse_pagina({}, mostrar_movs=False, diagnostico="página 2"))
    return subiu or LINHA


# ---------------------------------------------------------------------------
# Falcão
# ---------------------------------------------------------------------------


def _coletar_na_pasta_antiga(exc: BaseException, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A coleta na pasta antiga levanta ``exc``: observa se sobe, com ou sem a nota que manda repetir."""
    inp = InputListarDecisoesFalcao(pesquisa="dano", retomada=str(tmp_path / "pasta"), ordenacao="menos_recente")

    def coletar(*_args: Any, **_kwargs: Any) -> NoReturn:
        raise exc

    try:
        with _sem_espera_nem_aviso(monkeypatch):
            coletar_na_pasta_antiga(
                inp, {"colecao": "acordaos", "q": "dano"}, dividir=False, coletar=coletar, coletar_dividindo=coletar
            )
    except BaseException as erro:
        notas = " ".join(notas_do_erro(erro))
        com_nota = "Repita a chamada com a mesma retomada=" in notas
        if erro is exc:
            return NOTA if com_nota else SEM_NOTA
        if isinstance(erro, ColetaParcialError) and erro.falhas is getattr(exc, "falhas", None) and com_nota:
            return JUNTA
        raise
    return LINHA


# ---------------------------------------------------------------------------
# JusBR
# ---------------------------------------------------------------------------

_JUSBR_CNJ_1 = "00000000000000000000"
_JUSBR_CNJ_2 = "11111111111111111111"


def _jusbr_tentar(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """``cpopg`` de dois CNJs; a listagem do 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    scraper = jus.scraper("jusbr", sleep_time=0.0)
    scraper.auth(jwt.encode({"sub": "t", "exp": 9999999999}, "0123456789abcdef0123456789abcdef-k", algorithm="HS256"))
    pedidos: list[str] = []

    def pedir(_metodo: str, url: str, **_kwargs: Any) -> requests.Response:
        pedidos.append(url)
        if _JUSBR_CNJ_1 in url:
            raise exc
        return _resposta(url, '{"content": []}')

    monkeypatch.setattr(scraper, "_request_with_retry", pedir)
    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: scraper.cpopg([_JUSBR_CNJ_1, _JUSBR_CNJ_2]))
    return subiu or (LINHA if any(_JUSBR_CNJ_2 in url for url in pedidos) else ENCERRA)


# ---------------------------------------------------------------------------
# PDPJ
# ---------------------------------------------------------------------------

_PDPJ_TOKEN = (
    "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
    "eyJzdWIiOiJ0ZXN0IiwiZXhwIjo5OTk5OTk5OTk5LCJpYXQiOjE3MDAwMDAwMDB9."
)
_PROC = "10029886420194014100"
_OUTRO = "00000011120248260100"


def _pdpj(monkeypatch: pytest.MonkeyPatch, responder: Callable[[str], requests.Response]) -> tuple[Any, list[str]]:
    """O raspador do PDPJ com o pedido trocado: a URL de ``_OUTRO`` vai a ``responder``; a de ``_PROC`` levanta."""
    scraper = jus.scraper("pdpj", sleep_time=0)
    scraper.auth(_PDPJ_TOKEN)
    pedidos: list[str] = []

    def pedir(_metodo: str, url: str, **_kwargs: Any) -> requests.Response:
        pedidos.append(url)
        return responder(url)

    monkeypatch.setattr(scraper, "_request_with_retry", pedir)
    return scraper, pedidos


def _pdpj_consultar_processo(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """``cpopg`` de dois CNJs; o 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""

    def responder(url: str) -> requests.Response:
        if _PROC in url:
            raise exc
        return _resposta(url, load_sample("pdpj", "cpopg/processo_encontrado.json"))

    scraper, pedidos = _pdpj(monkeypatch, responder)
    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: scraper.cpopg([_PROC, _OUTRO]))
    return subiu or (LINHA if any(_OUTRO in url for url in pedidos) else ENCERRA)


def _pdpj_buscar_conteudo(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """``download_documents`` de dois processos; o texto do 1º levanta ``exc``. O do 2º diz se o lote seguiu."""

    def responder(url: str) -> requests.Response:
        if _PROC in url:
            raise exc
        return _resposta(url, "texto", content_type="text/plain")

    scraper, pedidos = _pdpj(monkeypatch, responder)
    docs = pd.DataFrame([
        {"processo": _PROC, "numero_processo": _PROC, "id_documento": "doc-a"},
        {"processo": _OUTRO, "numero_processo": _OUTRO, "id_documento": "doc-b"},
    ])
    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: scraper.download_documents(docs))
    return subiu or (LINHA if any(_OUTRO in url for url in pedidos) else ENCERRA)


def _paginar_pesquisa(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A página 1 traz uma linha e o cursor; a 2 levanta ``exc``."""

    def ler_pagina(_cursor: list[Any] | None, pagina: int) -> tuple[list[dict[str, Any]], list[Any], int]:
        if pagina == 1:
            return [{"numeroProcesso": _PROC}], [1, "a"], 10
        raise exc

    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: paginar_pesquisa(ler_pagina, None))
    return subiu or LINHA


def _pesquisa_sem_registro(exc: BaseException, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    def pedir(*_args: Any, **_kwargs: Any) -> requests.Response:
        raise exc

    with _sem_espera_nem_aviso(monkeypatch):
        subiu = sobe_ou(exc, lambda: pesquisa_sem_registro(pedir, _PROC))
    return subiu or LINHA


PONTOS: dict[str, Ponto] = {
    "aggregators/datajud/client.py:DatajudScraper.contar_processos": Ponto(esperado_no_lote, _contar_processos),
    "aggregators/datajud/client.py:DatajudScraper._buscar_pedaco": Ponto(esperado_na_pagina, _buscar_pedaco),
    "aggregators/datajud/client.py:_parse_pagina": Ponto(esperado_na_pagina, _parse_pagina),
    "aggregators/falcao/_checkpoint.py:coletar_na_pasta_antiga": Ponto(
        esperado_na_pasta_antiga, _coletar_na_pasta_antiga
    ),
    "aggregators/jusbr/client.py:_tentar": Ponto(esperado_no_lote, _jusbr_tentar),
    "aggregators/pdpj/client.py:PdpjScraper._consultar_processo": Ponto(esperado_no_lote, _pdpj_consultar_processo),
    "aggregators/pdpj/download.py:buscar_conteudo": Ponto(esperado_no_lote, _pdpj_buscar_conteudo),
    "aggregators/pdpj/download.py:paginar_pesquisa": Ponto(esperado_na_pagina, _paginar_pesquisa),
    "aggregators/pdpj/download.py:pesquisa_sem_registro": Ponto(esperado_sem_encerramento, _pesquisa_sem_registro),
}
