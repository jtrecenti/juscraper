"""``capture_getarquivo_sem_caschecked`` dos scripts de captura: só a página do CAS é gravada.

A página é a que ``cjsg/getArquivo.do`` serve sem ``casChecked`` no TJSP e no
TJMS; o sample de cada um é o que a função gravou.
"""
from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
import responses

from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.fixtures.capture import _util

SEM_CASCHECKED = "acordao/getarquivo_sem_caschecked.html"
TRIBUNAIS = pytest.mark.parametrize(
    ("tribunal", "base", "cd_acordao"),
    [("tjsp", "https://esaj.tjsp.jus.br/", "20401626"), ("tjms", "https://esaj.tjms.jus.br/", "122903")],
)


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(_util, "dump", mock)
    return mock


def _capturar(tribunal: str, base: str, cd_acordao: str) -> None:
    _util.capture_getarquivo_sem_caschecked(tribunal, _util.build_session(), base, cd_acordao)


@TRIBUNAIS
@responses.activate
def test_pagina_do_cas_grava(dump: MagicMock, tribunal: str, base: str, cd_acordao: str) -> None:
    pagina = load_sample_bytes(tribunal, SEM_CASCHECKED)
    responses.get(f"{base}cjsg/getArquivo.do", body=pagina)
    _capturar(tribunal, base, cd_acordao)
    dump.assert_called_once_with(_util.samples_dir_for(tribunal, "acordao") / "getarquivo_sem_caschecked.html", pagina)


@TRIBUNAIS
@responses.activate
def test_pdf_avisa_e_nao_grava(
    dump: MagicMock, caplog: pytest.LogCaptureFixture, tribunal: str, base: str, cd_acordao: str
) -> None:
    responses.get(f"{base}cjsg/getArquivo.do", body=PDF_FALSO, content_type="application/pdf")
    with caplog.at_level(logging.WARNING, logger=_util.logger.name):
        _capturar(tribunal, base, cd_acordao)
    assert "getarquivo_sem_caschecked.html fica como está" in caplog.text
    dump.assert_not_called()


@TRIBUNAIS
@responses.activate
def test_outra_pagina_interrompe(dump: MagicMock, tribunal: str, base: str, cd_acordao: str) -> None:
    responses.get(f"{base}cjsg/getArquivo.do", body=load_sample_bytes(tribunal, "cjsg/single_page.html"))
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        _capturar(tribunal, base, cd_acordao)
    dump.assert_not_called()
