"""Páginas de recusa e de erro do script de captura do TJSP: só a página esperada, com HTTP 200, é gravada."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from unittest.mock import MagicMock

import pytest
import requests
import responses

from tests._helpers import load_sample_bytes, params_enviados
from tests.fixtures.capture import tjsp

BASE = tjsp.ESAJ_BASE
NAO_LISTADO = "acordao/verificar_acesso_nao_listado.html"
NAO_VALIDADO = "documentos/acesso_nao_validado.html"
MENSAGEM_DE_ERRO = "cpopg/search_mensagem_de_erro.html"
URL_DA_PASTA = f"{BASE}pastadigital/abrirPastaProcessoDigital.do?x=1".encode()
SEM_INFORMACOES = "cpopg/search_sem_informacoes.html"
OUTRA_PAGINA = "cpopg/search.html"
PASTA = "documentos/pasta_175634201.html"


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(tjsp, "dump", mock)
    return mock


def _gravados(dump: MagicMock) -> list[str]:
    return [chamada.args[0].name for chamada in dump.call_args_list]


# ---------- verificarAcessoMovimentacao.do sem as movimentações ----------


def _registrar_verificar(body: bytes, status: int = 200) -> None:
    responses.get(f"{BASE}cposg/search.do", body=b"")
    responses.get(f"{BASE}cposg/verificarAcessoMovimentacao.do", body=body, status=status)


@responses.activate
def test_verificar_acesso_recusa_grava(dump: MagicMock) -> None:
    _registrar_verificar(load_sample_bytes("tjsp", NAO_LISTADO))
    tjsp.capture_verificar_acesso_nao_listado()
    assert _gravados(dump) == ["verificar_acesso_nao_listado.html"]


@responses.activate
def test_verificar_acesso_liberado_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    _registrar_verificar(URL_DA_PASTA)
    with caplog.at_level(logging.WARNING, logger=tjsp.logger.name):
        tjsp.capture_verificar_acesso_nao_listado()
    assert "verificar_acesso_nao_listado.html fica como está" in caplog.text
    dump.assert_not_called()


@pytest.mark.parametrize(
    ("corpo", "status"),
    [
        (lambda: load_sample_bytes("tjsp", OUTRA_PAGINA), 200),
        (lambda: load_sample_bytes("tjsp", NAO_LISTADO), 403),
        (lambda: load_sample_bytes("tjsp", NAO_LISTADO), 500),
        (lambda: URL_DA_PASTA, 500),
    ],
    ids=["sem-marcador", "http-403", "http-500", "pasta-http-500"],
)
@responses.activate
def test_verificar_acesso_outra_resposta_interrompe(
    dump: MagicMock, corpo: Callable[[], bytes], status: int
) -> None:
    _registrar_verificar(corpo(), status)
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjsp.capture_verificar_acesso_nao_listado()
    dump.assert_not_called()


# ---------- pasta digital sem listar o documento ----------


def _resposta(body: bytes, status: int = 200) -> requests.Response:
    responses.get(f"{BASE}cpopg/abrirDocumentoVinculadoMovimentacao.do", body=body, status=status)
    return requests.get(f"{BASE}cpopg/abrirDocumentoVinculadoMovimentacao.do", timeout=1)


@responses.activate
def test_acesso_nao_validado_grava(dump: MagicMock) -> None:
    tjsp.gravar_acesso_nao_validado(_resposta(load_sample_bytes("tjsp", NAO_VALIDADO)))
    assert _gravados(dump) == ["acesso_nao_validado.html"]


@responses.activate
def test_pasta_aberta_avisa_e_nao_grava(dump: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=tjsp.logger.name):
        tjsp.gravar_acesso_nao_validado(_resposta(load_sample_bytes("tjsp", PASTA)))
    assert "acesso_nao_validado.html fica como está" in caplog.text
    dump.assert_not_called()


@pytest.mark.parametrize(
    ("sample", "status"),
    [(OUTRA_PAGINA, 200), (NAO_VALIDADO, 403), (NAO_VALIDADO, 500), (PASTA, 500)],
    ids=["sem-marcador", "http-403", "http-500", "pasta-http-500"],
)
@responses.activate
def test_pasta_outra_resposta_interrompe(dump: MagicMock, sample: str, status: int) -> None:
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjsp.gravar_acesso_nao_validado(_resposta(load_sample_bytes("tjsp", sample), status))
    dump.assert_not_called()


# ---------- busca do cpopg com tipo de pesquisa inválido ----------


def _registrar_busca_com_erro(body: bytes, status: int = 200) -> None:
    responses.get(f"{BASE}cpopg/open.do", body=b"")
    responses.get(f"{BASE}cpopg/search.do", body=body, status=status)


@responses.activate
def test_busca_com_erro_grava(dump: MagicMock) -> None:
    _registrar_busca_com_erro(load_sample_bytes("tjsp", MENSAGEM_DE_ERRO))
    tjsp.capture_cpopg_busca_com_erro()
    assert params_enviados(responses.calls[1].request)["dadosConsulta.tipoNuProcesso"] == "INVALIDO"
    assert _gravados(dump) == ["search_mensagem_de_erro.html"]


@pytest.mark.parametrize(
    ("sample", "status"),
    [(OUTRA_PAGINA, 200), (MENSAGEM_DE_ERRO, 403), (MENSAGEM_DE_ERRO, 500)],
    ids=["sem-marcador", "http-403", "http-500"],
)
@responses.activate
def test_busca_com_erro_outra_resposta_interrompe(dump: MagicMock, sample: str, status: int) -> None:
    _registrar_busca_com_erro(load_sample_bytes("tjsp", sample), status)
    with pytest.raises(RuntimeError, match="nada foi gravado"):
        tjsp.capture_cpopg_busca_com_erro()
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
