"""Conferência das buscas do script de captura do TJGO, com e sem o bloqueio do Turnstile."""
from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
import requests
import responses
from pytest_mock import MockerFixture

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjgo.download import SEARCH_URL
from tests._helpers import load_sample_bytes
from tests.fixtures.capture import tjgo

BLOQUEADA = "cjsg/blocked_turnstile.html"
RESULTADOS = "cjsg/results_normal_page_01.html"
OUTRA_PAGINA = "cjsg/consulta_jurisprudencia.js"


@pytest.fixture
def dump(mocker: MockerFixture) -> MagicMock:
    mock: MagicMock = mocker.patch.object(tjgo, "dump")
    return mock


def _registrar(*samples: str, status: int = 200) -> None:
    """GET do formulário e um POST por sample, na ordem; o último se repete."""
    responses.get(SEARCH_URL, body=b"", status=200)
    for sample in samples:
        responses.post(SEARCH_URL, body=load_sample_bytes("tjgo", sample), status=status)


@responses.activate
def test_busca_vazia_grava_o_bloqueio(dump: MagicMock) -> None:
    _registrar(BLOQUEADA)
    tjgo.capture_turnstile()
    dump.assert_called_once_with(
        tjgo.samples_dir_for("tjgo", "cjsg") / "blocked_turnstile.html", load_sample_bytes("tjgo", BLOQUEADA)
    )


@responses.activate
def test_busca_com_resultados_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    _registrar(RESULTADOS)
    with caplog.at_level(logging.WARNING, logger=tjgo.logger.name):
        tjgo.capture_turnstile()
    assert "blocked_turnstile.html fica como está" in caplog.text
    dump.assert_not_called()


@pytest.mark.parametrize(
    ("sample", "status", "erro"),
    [
        (OUTRA_PAGINA, 200, PaginaInesperadaError),
        (BLOQUEADA, 403, requests.HTTPError),
        (BLOQUEADA, 500, requests.HTTPError),
    ],
)
@responses.activate
def test_outra_resposta_interrompe_sem_gravar(
    dump: MagicMock, sample: str, status: int, erro: type[Exception]
) -> None:
    _registrar(sample, status=status)
    with pytest.raises(erro):
        tjgo.capture_turnstile()
    dump.assert_not_called()


@responses.activate
def test_main_grava_as_quatro_buscas(dump: MagicMock) -> None:
    _registrar(RESULTADOS, RESULTADOS, RESULTADOS, "cjsg/no_results.html")
    tjgo.main()
    assert [chamada.args[0].name for chamada in dump.call_args_list] == [nome for nome, *_ in tjgo.BUSCAS]


@pytest.mark.parametrize(
    ("samples", "erro", "mensagem"),
    [
        ((BLOQUEADA,), SystemExit, "voltou sem resultados"),
        ((RESULTADOS,), SystemExit, "trouxe resultados"),
        ((RESULTADOS, OUTRA_PAGINA), PaginaInesperadaError, "página da busca"),
    ],
)
@responses.activate
def test_main_nao_grava_nada_se_uma_busca_falha(
    dump: MagicMock, samples: tuple[str, ...], erro: type[Exception], mensagem: str
) -> None:
    _registrar(*samples)
    with pytest.raises(erro, match=mensagem):
        tjgo.main()
    dump.assert_not_called()
