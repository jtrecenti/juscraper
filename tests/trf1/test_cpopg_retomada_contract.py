"""Contrato da retomada no ``cpopg`` da família ``_pje_api`` (TRF1 e TRF3), pelo TRF1.

Cada CNJ vai para a pasta como a linha do ``cpopg`` (unidade ``item``); o
``cposg`` e o TRF3 passam pelo mesmo ``PJeAPIScraper._consulta``.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts._pje_api.download import busca_url
from juscraper.courts.trf1.client import API_URL_1G, APLICACAO_1G
from tests import _pje_api

SAMPLES = Path(__file__).parent / "samples" / "cpopg"
CNJ_SEM_RESULTADO = "00000000020994010000"
CNJ_PAGINADO = "10030632720234013304"
CNJ_NORMAL = "10088283520214013502"
CNJS = [CNJ_SEM_RESULTADO, CNJ_PAGINADO, CNJ_NORMAL]
NUMEROS = {
    CNJ_SEM_RESULTADO: "0000000-00.2099.4.01.0000",
    CNJ_PAGINADO: "1003063-27.2023.4.01.3304",
    CNJ_NORMAL: "1008828-35.2021.4.01.3502",
}


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


def _registrar(cnj: str, falha: Exception | None = None) -> None:
    """A busca, ``/dados`` e os recursos do CNJ; com ``falha``, só a busca, que levanta."""
    if falha is not None:
        responses.add(
            responses.GET,
            busca_url(API_URL_1G),
            body=falha,
            match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[cnj]})],
        )
    elif cnj == CNJ_SEM_RESULTADO:
        responses.add(
            responses.GET,
            busca_url(API_URL_1G),
            json=_pje_api.carregar(SAMPLES, "sem_resultado_busca.json"),
            match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[cnj]})],
        )
    else:
        _pje_api.registrar_processo(APLICACAO_1G, SAMPLES, "paginado" if cnj == CNJ_PAGINADO else "normal")


def _buscados() -> list[str]:
    """Os números pedidos à busca, na ordem."""
    return [
        parse_qs(urlparse(str(chamada.request.url)).query)["numeroProcesso"][0]
        for chamada in responses.calls
        if "numeroProcesso" in str(chamada.request.url)
    ]


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tmp_path) -> None:
    """A interrupção (Ctrl+C) no 3º CNJ deixa os dois primeiros na pasta; a retomada pede só o 3º."""
    trf1 = jus.scraper("trf1", sleep_time=0)
    _registrar(CNJ_SEM_RESULTADO)
    _registrar(CNJ_PAGINADO)

    def interromper(_request):
        raise KeyboardInterrupt

    responses.add_callback(
        responses.GET,
        busca_url(API_URL_1G),
        callback=interromper,
        match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[CNJ_NORMAL]})],
    )
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        trf1.cpopg(CNJS, retomada=pasta)
    assert trf1.cpopg_parse(str(pasta))["id_cnj"].tolist() == CNJS[:2]

    responses.reset()
    _registrar(CNJ_NORMAL)
    resultado = trf1.cpopg(CNJS, retomada=pasta)
    assert _buscados() == [NUMEROS[CNJ_NORMAL]]

    _registrar(CNJ_SEM_RESULTADO)
    _registrar(CNJ_PAGINADO)
    sem_pasta = trf1.cpopg(CNJS)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)


@responses.activate
def test_falha_passageira_e_pedida_de_novo_e_o_ausente_fica(tmp_path) -> None:
    """O CNJ que a busca não acha é resposta (sem motivo) e não é pedido de novo; ``conexao`` é passageira."""
    trf1 = jus.scraper("trf1", sleep_time=0)
    _registrar(CNJ_SEM_RESULTADO)
    _registrar(CNJ_PAGINADO)
    _registrar(CNJ_NORMAL, requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=CNJ_NORMAL):
        primeira = trf1.cpopg(CNJS, retomada=pasta)
    assert primeira["motivo_falha"].tolist() == [None, None, "conexao"]

    responses.reset()
    _registrar(CNJ_NORMAL)
    segunda = trf1.cpopg(CNJS, retomada=pasta)

    assert _buscados() == [NUMEROS[CNJ_NORMAL]]
    assert segunda["motivo_falha"].tolist() == [None, None, None]
    assert segunda["processo"].tolist()[1:] == [NUMEROS[CNJ_PAGINADO], NUMEROS[CNJ_NORMAL]]


@responses.activate
def test_outra_lista_e_recusada_antes_de_pedir(tmp_path) -> None:
    trf1 = jus.scraper("trf1", sleep_time=0)
    for cnj in CNJS:
        _registrar(cnj)
    pasta = tmp_path / "retomada"
    trf1.cpopg(CNJS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="id_cnj"):
        trf1.cpopg(CNJS[::-1], retomada=pasta)
    assert not responses.calls


@responses.activate
def test_download_devolve_a_pasta_que_o_parse_le(tmp_path) -> None:
    """``cpopg_download`` grava a linha do ``cpopg``; a mesma pasta serve ao ``cpopg`` sem pedir nada."""
    trf1 = jus.scraper("trf1", sleep_time=0)
    for cnj in CNJS:
        _registrar(cnj)
    pasta = trf1.cpopg_download(CNJS, retomada=tmp_path / "retomada")
    assert pasta == str(tmp_path / "retomada")
    lida = trf1.cpopg_parse(pasta)
    responses.reset()

    pd.testing.assert_frame_equal(trf1.cpopg(CNJS, retomada=pasta), lida)
    assert not responses.calls
    assert lida["id_cnj"].tolist() == CNJS
    assert len(lida["movimentacoes"][1]) == 55
