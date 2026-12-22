"""Contrato da retomada no ``cpopg`` da família ``_pje_api`` (TRF1 e TRF3), pelo TRF1.

Cada CNJ vai para a pasta como a linha do ``cpopg`` (unidade ``item``); o
``cposg`` e o TRF3 passam pelo mesmo ``PJeAPIScraper._consulta``.
"""

from __future__ import annotations

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.courts._pje_api.download import documento_download_url
from juscraper.courts.trf1.client import API_URL_1G
from tests import _pje_api
from tests._helpers import load_sample_bytes, urls_enviadas
from tests.trf1._cpopg_retomada_contract import CNJ_PAGINADO, SAMPLES, _buscados, _registrar


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


def _documentos(cenario: str) -> list[str]:
    return [d["id"] for d in _pje_api.itens_do_cenario(SAMPLES, cenario, "documentos")]


def _registrar_pdf(id_documento: str, falha: Exception | None = None) -> None:
    responses.add(
        responses.GET,
        documento_download_url(API_URL_1G, id_documento),
        body=falha if falha is not None else load_sample_bytes("trf1", "cpopg_pecas/documento.pdf"),
        content_type="application/pdf",
    )


def _documentos_pedidos() -> list[str]:
    """Os ids dos documentos pedidos, na ordem."""
    return [url.split("/documentos/")[1].split("/")[0] for url in urls_enviadas() if "/documentos/" in url]


@responses.activate
def test_peca_de_falha_passageira_faz_a_retomada_pedir_o_processo_e_so_a_peca_que_falta(tmp_path) -> None:
    """O processo com peça que falhou por rede volta a ser pedido; o PDF já gravado não é pedido de novo.

    Antes, o processo ficava na pasta como pronto, e a peça nunca era pedida
    de novo. Na terceira chamada, com tudo gravado, nada é pedido.
    """
    ids = _documentos("paginado")
    pasta, diretorio = tmp_path / "retomada", tmp_path / "pecas"
    trf1 = jus.scraper("trf1", sleep_time=0)

    def consultar() -> pd.DataFrame:
        return trf1.cpopg([CNJ_PAGINADO], download_pecas=True, diretorio=diretorio, retomada=pasta)

    _registrar(CNJ_PAGINADO)
    for id_documento in ids:
        _registrar_pdf(id_documento, requests.ConnectionError("caiu") if id_documento == ids[1] else None)
    with pytest.warns(UserWarning, match=rf"peça {ids[1]}: conexao"):
        primeira = consultar()
    assert primeira["motivo_falha"].tolist() == [None]
    assert primeira["pecas_falhas"][0] == [{"id": ids[1], "motivo_falha": "conexao"}]

    responses.reset()
    _registrar(CNJ_PAGINADO)
    for id_documento in ids:
        _registrar_pdf(id_documento)
    segunda = consultar()

    assert _buscados() == [CNJ_PAGINADO]
    assert _documentos_pedidos() == [ids[1]]
    assert segunda["pecas"][0] == [str(diretorio / CNJ_PAGINADO / f"{i}.pdf") for i in ids]
    assert segunda["pecas_falhas"][0] == []

    responses.reset()
    pd.testing.assert_frame_equal(consultar(), segunda)
    assert not responses.calls


@responses.activate
def test_pdf_ja_baixado_nao_e_pedido_de_novo_sem_retomada(tmp_path) -> None:
    """Repetir a chamada no mesmo ``diretorio`` pede o processo, mas só os PDFs que faltam.

    O arquivo vazio ou que não começa com ``%PDF-`` conta como faltando.
    """
    ids = _documentos("paginado")
    pdf = load_sample_bytes("trf1", "cpopg_pecas/documento.pdf")
    pasta_do_processo = tmp_path / CNJ_PAGINADO
    pasta_do_processo.mkdir()
    (pasta_do_processo / f"{ids[0]}.pdf").write_bytes(pdf)
    (pasta_do_processo / f"{ids[1]}.pdf").write_bytes(b"")
    (pasta_do_processo / f"{ids[2]}.pdf").write_bytes(b"<html>erro</html>")
    _registrar(CNJ_PAGINADO)
    for id_documento in ids:
        _registrar_pdf(id_documento)

    df = jus.scraper("trf1", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=tmp_path)

    assert _documentos_pedidos() == ids[1:]
    assert df.iloc[0]["pecas"] == [str(pasta_do_processo / f"{i}.pdf") for i in ids]
    assert all((pasta_do_processo / f"{i}.pdf").read_bytes() == pdf for i in ids)


@responses.activate
def test_diretorio_escrito_de_outro_jeito_retoma_a_mesma_pasta(tmp_path) -> None:
    """O ``diretorio`` em texto com barra no fim e em ``Path`` é a mesma busca: a pasta retoma, sem pedir nada."""
    ids = _documentos("paginado")
    pasta, diretorio = tmp_path / "retomada", tmp_path / "pecas"
    trf1 = jus.scraper("trf1", sleep_time=0)
    _registrar(CNJ_PAGINADO)
    for id_documento in ids:
        _registrar_pdf(id_documento)
    trf1.cpopg([CNJ_PAGINADO], download_pecas=True, diretorio=f"{diretorio}/", retomada=pasta)
    responses.reset()

    df = trf1.cpopg([CNJ_PAGINADO], download_pecas=True, diretorio=diretorio, retomada=pasta)

    assert not responses.calls
    assert df["pecas"][0] == [str(diretorio / CNJ_PAGINADO / f"{i}.pdf") for i in ids]
