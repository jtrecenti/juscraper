"""Páginas de recusa e de erro do script de captura do TJSP: só a página esperada é gravada."""
from __future__ import annotations

import logging
import re
from unittest.mock import MagicMock

import pytest
import requests
import responses
from pytest_mock import MockerFixture

from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.fixtures.capture import tjsp

BASE = tjsp.ESAJ_BASE
SEM_CASCHECKED = "acordao/getarquivo_sem_caschecked.html"
NAO_LISTADO = "acordao/verificar_acesso_nao_listado.html"
NAO_VALIDADO = "documentos/acesso_nao_validado.html"
SEM_INFORMACOES = "cpopg/search_sem_informacoes.html"
OUTRA_PAGINA = "cpopg/search.html"


@pytest.fixture
def dump(mocker: MockerFixture) -> MagicMock:
    mock: MagicMock = mocker.patch.object(tjsp, "dump")
    return mock


def _gravados(dump: MagicMock) -> list[str]:
    return [chamada.args[0].name for chamada in dump.call_args_list]


# ---------- getArquivo.do sem casChecked ----------


@responses.activate
def test_getarquivo_pagina_do_cas_grava(dump: MagicMock) -> None:
    responses.get(f"{BASE}cjsg/getArquivo.do", body=load_sample_bytes("tjsp", SEM_CASCHECKED))
    tjsp.capture_getarquivo_sem_caschecked()
    assert _gravados(dump) == ["getarquivo_sem_caschecked.html"]


@responses.activate
def test_getarquivo_pdf_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    responses.get(f"{BASE}cjsg/getArquivo.do", body=PDF_FALSO, content_type="application/pdf")
    with caplog.at_level(logging.WARNING, logger=tjsp.logger.name):
        tjsp.capture_getarquivo_sem_caschecked()
    assert "getarquivo_sem_caschecked.html fica como está" in caplog.text
    dump.assert_not_called()


@responses.activate
def test_getarquivo_outra_pagina_interrompe(dump: MagicMock) -> None:
    responses.get(f"{BASE}cjsg/getArquivo.do", body=load_sample_bytes("tjsp", OUTRA_PAGINA))
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjsp.capture_getarquivo_sem_caschecked()
    dump.assert_not_called()


# ---------- verificarAcessoMovimentacao.do sem as movimentações ----------


def _registrar_verificar(body: bytes) -> None:
    responses.get(f"{BASE}cposg/search.do", body=b"")
    responses.get(f"{BASE}cposg/verificarAcessoMovimentacao.do", body=body)


@responses.activate
def test_verificar_acesso_recusa_grava(dump: MagicMock) -> None:
    _registrar_verificar(load_sample_bytes("tjsp", NAO_LISTADO))
    tjsp.capture_verificar_acesso_nao_listado()
    assert _gravados(dump) == ["verificar_acesso_nao_listado.html"]


@responses.activate
def test_verificar_acesso_liberado_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    _registrar_verificar(f"{BASE}pastadigital/abrirPastaProcessoDigital.do?x=1".encode())
    with caplog.at_level(logging.WARNING, logger=tjsp.logger.name):
        tjsp.capture_verificar_acesso_nao_listado()
    assert "verificar_acesso_nao_listado.html fica como está" in caplog.text
    dump.assert_not_called()


@responses.activate
def test_verificar_acesso_outra_pagina_interrompe(dump: MagicMock) -> None:
    _registrar_verificar(load_sample_bytes("tjsp", OUTRA_PAGINA))
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjsp.capture_verificar_acesso_nao_listado()
    dump.assert_not_called()


# ---------- pasta digital sem listar o documento ----------


def _resposta(body: bytes) -> requests.Response:
    responses.get(f"{BASE}cpopg/abrirDocumentoVinculadoMovimentacao.do", body=body)
    return requests.get(f"{BASE}cpopg/abrirDocumentoVinculadoMovimentacao.do", timeout=1)


@responses.activate
def test_acesso_nao_validado_grava(dump: MagicMock) -> None:
    tjsp.gravar_acesso_nao_validado(_resposta(load_sample_bytes("tjsp", NAO_VALIDADO)))
    assert _gravados(dump) == ["acesso_nao_validado.html"]


@responses.activate
def test_pasta_aberta_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=tjsp.logger.name):
        tjsp.gravar_acesso_nao_validado(_resposta(load_sample_bytes("tjsp", "documentos/pasta_175634201.html")))
    assert "acesso_nao_validado.html fica como está" in caplog.text
    dump.assert_not_called()


@responses.activate
def test_pasta_outra_pagina_interrompe(dump: MagicMock) -> None:
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjsp.gravar_acesso_nao_validado(_resposta(load_sample_bytes("tjsp", OUTRA_PAGINA)))
    dump.assert_not_called()


# ---------- busca do cpopg por número sem processo ----------


@responses.activate
def test_busca_sem_informacoes_grava(dump: MagicMock) -> None:
    responses.get(f"{BASE}cpopg/search.do", body=load_sample_bytes("tjsp", OUTRA_PAGINA))
    responses.get(f"{BASE}cpopg/search.do", body=load_sample_bytes("tjsp", SEM_INFORMACOES))
    responses.get(f"{BASE}cpopg/show.do", body=b"")
    tjsp.capture_cpopg_html("1000149-71.2024.8.26.0346")
    assert _gravados(dump)[:2] == ["search.html", "search_sem_informacoes.html"]


@responses.activate
def test_busca_por_numero_sem_processo_com_outra_pagina_interrompe(dump: MagicMock) -> None:
    responses.get(f"{BASE}cpopg/search.do", body=load_sample_bytes("tjsp", OUTRA_PAGINA))
    with pytest.raises(RuntimeError, match=re.escape("search_sem_informacoes.html não foi regravado")):
        tjsp.capture_cpopg_html("1000149-71.2024.8.26.0346")
    assert _gravados(dump) == ["search.html"]
