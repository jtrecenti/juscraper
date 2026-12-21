"""``capture_getarquivo_nao_pdf``: a página que ``cjsg/getArquivo.do`` serve no lugar do PDF.

Um caso por tribunal: a página do CAS sem ``casChecked`` (TJSP e TJMS), o
reCAPTCHA (TJAC) e "Arquivo não localizado" para um ``cdAcordao`` que não
existe (TJCE). A captura só grava a página com HTTP 200 e o marcador; se vier o
PDF, avisa e não grava.

O sample do CAS prova a premissa de :mod:`juscraper.courts._esaj.acordao_cjsg`:
o próprio eSAJ manda para a URL com ``casChecked=true``.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, NamedTuple
from unittest.mock import MagicMock

import pytest
import responses

from juscraper.core.download import tem_cabecalho_pdf
from juscraper.courts.tjac.client import TJACScraper
from juscraper.courts.tjce.client import TJCEScraper
from tests._helpers import PDF_FALSO, load_sample_bytes, params_enviados
from tests.fixtures.capture import _util, tjac, tjce, tjms, tjsp
from tests.fixtures.capture._util import SEM_CASCHECKED, PaginaNoLugarDoPdf


class Caso(NamedTuple):
    tribunal: str
    base: str
    cd_acordao: str
    pagina: PaginaNoLugarDoPdf


CASOS = [
    Caso("tjsp", tjsp.ESAJ_BASE, tjsp.ACORDAO_SEM_CASCHECKED, SEM_CASCHECKED),
    Caso("tjms", tjms.ESAJ_BASE, tjms.ACORDAO_SEM_CASCHECKED, SEM_CASCHECKED),
    Caso("tjac", TJACScraper.BASE_URL, tjac.ACORDAO_RECAPTCHA, tjac.RECAPTCHA),
    Caso("tjce", TJCEScraper.BASE_URL, tjce.ACORDAO_INEXISTENTE, tjce.NAO_LOCALIZADO),
]


def _por_tribunal(casos: list[Caso]) -> pytest.MarkDecorator:
    return pytest.mark.parametrize("caso", casos, ids=lambda caso: caso.tribunal)


def _pagina(caso: Caso) -> bytes:
    return load_sample_bytes(caso.tribunal, f"acordao/{caso.pagina.nome}")


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(_util, "dump", mock)
    return mock


@_por_tribunal([caso for caso in CASOS if caso.pagina is SEM_CASCHECKED])
def test_sem_caschecked_o_portal_redireciona_para_a_url_com_ele(caso: Caso) -> None:
    pagina = _pagina(caso)
    assert not tem_cabecalho_pdf(pagina)
    assert f"{caso.base}sajcas/verificarLogin.js".encode() in pagina
    assert f"/cjsg/getArquivo.do?cdAcordao={caso.cd_acordao}&cdForo=0&casChecked=true".encode() in pagina


def _registrar(caso: Caso, body: bytes, **kwargs: Any) -> None:
    responses.get(f"{caso.base}cjsg/getArquivo.do", body=body, **kwargs)


def _capturar(caso: Caso) -> None:
    _util.capture_getarquivo_nao_pdf(caso.tribunal, _util.build_session(), caso.base, caso.cd_acordao, caso.pagina)


@_por_tribunal(CASOS)
@responses.activate
def test_a_pagina_grava_o_sample(dump: MagicMock, caso: Caso) -> None:
    corpo = _pagina(caso)
    _registrar(caso, corpo)
    _capturar(caso)
    assert params_enviados(responses.calls[0].request) == {"cdAcordao": caso.cd_acordao, "cdForo": "0"}
    dump.assert_called_once_with(_util.samples_dir_for(caso.tribunal, "acordao") / caso.pagina.nome, corpo)


@_por_tribunal(CASOS)
@responses.activate
def test_pdf_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture, caso: Caso) -> None:
    _registrar(caso, PDF_FALSO, content_type="application/pdf")
    with caplog.at_level(logging.WARNING, logger=_util.logger.name):
        _capturar(caso)
    assert f"{caso.pagina.nome} fica como está" in caplog.text
    dump.assert_not_called()


@_por_tribunal(CASOS)
@pytest.mark.parametrize(
    ("corpo", "status"),
    [
        (lambda caso: load_sample_bytes(caso.tribunal, "cjsg/no_results.html"), 200),
        (_pagina, 403),
        (_pagina, 500),
        (lambda _caso: PDF_FALSO, 500),
    ],
    ids=["sem-marcador", "http-403", "http-500", "pdf-http-500"],
)
@responses.activate
def test_outra_resposta_interrompe_sem_gravar(
    dump: MagicMock, caso: Caso, corpo: Callable[[Caso], bytes], status: int
) -> None:
    _registrar(caso, corpo(caso), status=status)
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        _capturar(caso)
    dump.assert_not_called()
