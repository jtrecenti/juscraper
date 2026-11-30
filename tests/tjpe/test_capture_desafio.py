"""``capturar_desafio`` do script de captura do TJPE, com e sem o desafio do WAF."""
from __future__ import annotations

import logging

import pytest
import responses

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.download import LISTVIEW_PATH
from juscraper.courts.tjpe.consulta_publica import TJPEConsultaPublicaScraper
from tests._helpers import load_sample_bytes
from tests.fixtures.capture import tjpe_cpopg

URL = TJPEConsultaPublicaScraper.BASE_URL + LISTVIEW_PATH


@responses.activate
def test_desafio_202_devolve_a_pagina() -> None:
    desafio = load_sample_bytes("tjpe", "cpopg/waf_challenge.html")
    responses.get(URL, body=desafio, status=202)
    assert tjpe_cpopg.capturar_desafio() == {"waf_challenge.html": desafio}


@responses.activate
def test_formulario_200_avisa_e_nao_devolve_nada(caplog: pytest.LogCaptureFixture) -> None:
    responses.get(URL, body=load_sample_bytes("tjpe", "cpopg/form_initial.html"), status=200)
    with caplog.at_level(logging.WARNING, logger=tjpe_cpopg.logger.name):
        assert tjpe_cpopg.capturar_desafio() == {}
    assert "waf_challenge.html fica como está" in caplog.text


@pytest.mark.parametrize(
    ("sample", "status", "erro"),
    [
        ("detail_acesso_negado.html", 200, PaginaInesperadaError),
        ("form_initial.html", 202, RuntimeError),
        ("waf_challenge.html", 403, RuntimeError),
        ("waf_challenge.html", 500, RuntimeError),
    ],
)
@responses.activate
def test_outra_resposta_interrompe(sample: str, status: int, erro: type[Exception]) -> None:
    responses.get(URL, body=load_sample_bytes("tjpe", f"cpopg/{sample}"), status=status)
    with pytest.raises(erro):
        tjpe_cpopg.capturar_desafio()
