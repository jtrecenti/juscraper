"""``capture_getarquivo_recaptcha`` do script de captura do TJAC, com e sem o reCAPTCHA."""
from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
import responses
from pytest_mock import MockerFixture

from juscraper.courts.tjac.client import TJACScraper
from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.fixtures.capture import tjac

URL = f"{TJACScraper.BASE_URL}cjsg/getArquivo.do"
RECAPTCHA = "acordao/getarquivo_recaptcha.html"


@pytest.fixture
def dump(mocker: MockerFixture) -> MagicMock:
    mock: MagicMock = mocker.patch.object(tjac, "dump")
    return mock


@responses.activate
def test_recaptcha_grava_o_sample(dump: MagicMock) -> None:
    pagina = load_sample_bytes("tjac", RECAPTCHA)
    responses.get(URL, body=pagina, status=200)
    tjac.capture_getarquivo_recaptcha()
    dump.assert_called_once_with(tjac.samples_dir_for("tjac", "acordao") / "getarquivo_recaptcha.html", pagina)


@responses.activate
def test_pdf_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    responses.get(URL, body=PDF_FALSO, status=200, content_type="application/pdf")
    with caplog.at_level(logging.WARNING, logger=tjac.logger.name):
        tjac.capture_getarquivo_recaptcha()
    assert "getarquivo_recaptcha.html fica como está" in caplog.text
    dump.assert_not_called()


@pytest.mark.parametrize(
    ("sample", "status"),
    [("cjsg/results_normal_page_01.html", 200), (RECAPTCHA, 403), (RECAPTCHA, 500)],
)
@responses.activate
def test_outra_resposta_interrompe_sem_gravar(dump: MagicMock, sample: str, status: int) -> None:
    responses.get(URL, body=load_sample_bytes("tjac", sample), status=status)
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjac.capture_getarquivo_recaptcha()
    dump.assert_not_called()
