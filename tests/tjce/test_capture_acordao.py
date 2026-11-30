"""``capture_acordao_samples`` do script de captura do TJCE: só grava a página "Arquivo não localizado"."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import responses
from pytest_mock import MockerFixture

from juscraper.courts.tjce.client import TJCEScraper
from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.fixtures.capture import tjce

URL = f"{TJCEScraper.BASE_URL}cjsg/getArquivo.do"
NAO_LOCALIZADO = "acordao/arquivo_nao_localizado.html"


@pytest.fixture
def dump(mocker: MockerFixture) -> MagicMock:
    mock: MagicMock = mocker.patch.object(tjce, "dump")
    return mock


@responses.activate
def test_arquivo_nao_localizado_grava_o_sample(dump: MagicMock) -> None:
    pagina = load_sample_bytes("tjce", NAO_LOCALIZADO)
    responses.get(URL, body=pagina, status=200)
    tjce.capture_acordao_samples()
    dump.assert_called_once_with(tjce.samples_dir_for("tjce", "acordao") / "arquivo_nao_localizado.html", pagina)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (PDF_FALSO, 200),
        (load_sample_bytes("tjce", "cjsg/results_normal_page_01.html"), 200),
        (load_sample_bytes("tjce", NAO_LOCALIZADO), 500),
    ],
    ids=["pdf", "outra-pagina", "http-500"],
)
@responses.activate
def test_outra_resposta_interrompe_sem_gravar(dump: MagicMock, body: bytes, status: int) -> None:
    responses.get(URL, body=body, status=status)
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjce.capture_acordao_samples()
    dump.assert_not_called()
