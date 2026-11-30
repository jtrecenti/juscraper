"""``capturar_desafio`` do script de captura do TJPE com e sem o desafio do WAF.

Em 30/11/2026 o WAF respondeu o formulário com HTTP 200 ao cliente de linha de
comando, e o script parava antes de gravar qualquer sample. Agora ele avisa e
segue; outro status ou outra página continua interrompendo a captura.
"""
from __future__ import annotations

import logging

import pytest
import responses

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.download import LISTVIEW_PATH
from juscraper.courts.tjpe.consulta_publica import TJPEConsultaPublicaScraper
from tests._helpers import load_sample_bytes
from tests.fixtures.capture.tjpe_cpopg import capturar_desafio

URL = TJPEConsultaPublicaScraper.BASE_URL + LISTVIEW_PATH


@responses.activate
def test_desafio_202_devolve_a_pagina() -> None:
    desafio = load_sample_bytes("tjpe", "cpopg/waf_challenge.html")
    responses.get(URL, body=desafio, status=202)
    assert capturar_desafio() == desafio


@responses.activate
def test_formulario_200_avisa_e_devolve_none(caplog: pytest.LogCaptureFixture) -> None:
    responses.get(URL, body=load_sample_bytes("tjpe", "cpopg/form_initial.html"), status=200)
    with caplog.at_level(logging.WARNING, logger="tests.fixtures.capture.tjpe_cpopg"):
        assert capturar_desafio() is None
    assert "waf_challenge.html fica como está" in caplog.text


@responses.activate
def test_200_que_nao_e_o_formulario_levanta() -> None:
    responses.get(URL, body=load_sample_bytes("tjpe", "cpopg/detail_acesso_negado.html"), status=200)
    with pytest.raises(PaginaInesperadaError):
        capturar_desafio()


@pytest.mark.parametrize("status", [403, 500])
@responses.activate
def test_outro_status_levanta(status: int) -> None:
    responses.get(URL, body=load_sample_bytes("tjpe", "cpopg/waf_challenge.html"), status=status)
    with pytest.raises(RuntimeError, match=f"veio HTTP {status}"):
        capturar_desafio()
