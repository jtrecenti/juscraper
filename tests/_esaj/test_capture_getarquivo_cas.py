"""A página do CAS que ``cjsg/getArquivo.do`` serve sem ``casChecked`` no TJSP e no TJMS.

O sample de cada tribunal prova a premissa de
:mod:`juscraper.courts._esaj.acordao_cjsg` (o próprio eSAJ manda para a URL com
``casChecked=true``), e ``capture_getarquivo_sem_caschecked`` só grava essa página.
"""
from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
import responses

from juscraper.core.download import tem_cabecalho_pdf
from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.fixtures.capture import _util, tjms, tjsp

SEM_CASCHECKED = "acordao/getarquivo_sem_caschecked.html"
TRIBUNAIS = pytest.mark.parametrize(
    ("tribunal", "base", "cd_acordao"),
    [(m.__name__.rsplit(".", 1)[-1], m.ESAJ_BASE, m.ACORDAO_SEM_CASCHECKED) for m in (tjsp, tjms)],
)


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(_util, "dump", mock)
    return mock


@TRIBUNAIS
def test_sem_caschecked_o_portal_redireciona_para_a_url_com_ele(tribunal: str, base: str, cd_acordao: str) -> None:
    pagina = load_sample_bytes(tribunal, SEM_CASCHECKED)
    assert not tem_cabecalho_pdf(pagina)
    assert f"{base}sajcas/verificarLogin.js".encode() in pagina
    assert f"/cjsg/getArquivo.do?cdAcordao={cd_acordao}&cdForo=0&casChecked=true".encode() in pagina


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
