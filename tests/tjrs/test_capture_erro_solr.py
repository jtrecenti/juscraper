"""``capture_erro_solr`` do script de captura do TJRS, com e sem a recusa do Solr."""
from __future__ import annotations

import json
import logging
from unittest.mock import MagicMock

import pytest
import requests
import responses
from pytest_mock import MockerFixture

from juscraper.courts.tjrs.download import BASE_URL
from tests._helpers import load_sample_bytes
from tests.fixtures.capture import tjrs


@pytest.fixture
def dump(mocker: MockerFixture) -> MagicMock:
    mock: MagicMock = mocker.patch.object(tjrs, "dump")
    return mock


@responses.activate
def test_erro_do_solr_grava_o_sample(dump: MagicMock) -> None:
    erro = load_sample_bytes("tjrs", "cjsg/erro_solr.json")
    responses.post(BASE_URL, body=erro, status=200)
    tjrs.capture_erro_solr(requests.Session())
    dump.assert_called_once_with(tjrs.samples_dir_for("tjrs", "cjsg") / "erro_solr.json", erro)


@responses.activate
def test_busca_aceita_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    responses.post(BASE_URL, body=load_sample_bytes("tjrs", "cjsg/results_normal_page_01.json"), status=200)
    with caplog.at_level(logging.WARNING, logger=tjrs.logger.name):
        tjrs.capture_erro_solr(requests.Session())
    assert "erro_solr.json fica como está" in caplog.text
    dump.assert_not_called()


@pytest.mark.parametrize(
    ("body", "status", "erro"),
    [
        (b"<html>manutencao</html>", 200, json.JSONDecodeError),
        (load_sample_bytes("tjrs", "cjsg/erro_solr.json"), 500, requests.HTTPError),
    ],
    ids=["nao-json", "http-500"],
)
@responses.activate
def test_outra_resposta_interrompe_sem_gravar(
    dump: MagicMock, body: bytes, status: int, erro: type[Exception]
) -> None:
    responses.post(BASE_URL, body=body, status=status)
    with pytest.raises(erro):
        tjrs.capture_erro_solr(requests.Session())
    dump.assert_not_called()
