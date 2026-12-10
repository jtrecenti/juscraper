"""Contrato da retomada no ``cpopg`` da família ``_pje_api`` (TRF1 e TRF3), pelo TRF1.

Cada CNJ vai para a pasta como a linha do ``cpopg`` (unidade ``item``); o
``cposg`` e o TRF3 passam pelo mesmo ``PJeAPIScraper._consulta``.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts._pje_api.download import busca_url, documento_download_url
from juscraper.courts.trf1.client import API_URL_1G, APLICACAO_1G
from tests import _pje_api
from tests._helpers import load_sample_bytes, urls_enviadas

SAMPLES = Path(__file__).parent / "samples" / "cpopg"
CNJ_SEM_RESULTADO = "00000000020994010000"
CNJ_PAGINADO = "10030632720234013304"
CNJ_NORMAL = "10088283520214013502"
CNJS = [CNJ_SEM_RESULTADO, CNJ_PAGINADO, CNJ_NORMAL]
NUMEROS = {
    CNJ_SEM_RESULTADO: "0000000-00.2099.4.01.0000",
    CNJ_PAGINADO: "1003063-27.2023.4.01.3304",
    CNJ_NORMAL: "1008828-35.2021.4.01.3502",
}


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


def _registrar(cnj: str, falha: Exception | None = None) -> None:
    """A busca, ``/dados`` e os recursos do CNJ; com ``falha``, só a busca, que levanta."""
    if falha is not None:
        responses.add(
            responses.GET,
            busca_url(API_URL_1G),
            body=falha,
            match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[cnj]})],
        )
    elif cnj == CNJ_SEM_RESULTADO:
        responses.add(
            responses.GET,
            busca_url(API_URL_1G),
            json=_pje_api.carregar(SAMPLES, "sem_resultado_busca.json"),
            match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[cnj]})],
        )
    else:
        _pje_api.registrar_processo(APLICACAO_1G, SAMPLES, "paginado" if cnj == CNJ_PAGINADO else "normal")


def _buscados() -> list[str]:
    """Os números pedidos à busca, na ordem."""
    return [
        parse_qs(urlparse(str(chamada.request.url)).query)["numeroProcesso"][0]
        for chamada in responses.calls
        if "numeroProcesso" in str(chamada.request.url)
    ]


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tmp_path) -> None:
    """A interrupção (Ctrl+C) no 3º CNJ deixa os dois primeiros na pasta; a retomada pede só o 3º."""
    trf1 = jus.scraper("trf1", sleep_time=0)
    _registrar(CNJ_SEM_RESULTADO)
    _registrar(CNJ_PAGINADO)

    def interromper(_request):
        raise KeyboardInterrupt

    responses.add_callback(
        responses.GET,
        busca_url(API_URL_1G),
        callback=interromper,
        match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[CNJ_NORMAL]})],
    )
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        trf1.cpopg(CNJS, retomada=pasta)
    assert trf1.cpopg_parse(str(pasta))["id_cnj"].tolist() == CNJS[:2]

    responses.reset()
    _registrar(CNJ_NORMAL)
    resultado = trf1.cpopg(CNJS, retomada=pasta)
    assert _buscados() == [NUMEROS[CNJ_NORMAL]]

    _registrar(CNJ_SEM_RESULTADO)
    _registrar(CNJ_PAGINADO)
    sem_pasta = trf1.cpopg(CNJS)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)


@responses.activate
def test_falha_passageira_e_pedida_de_novo_e_o_ausente_fica(tmp_path) -> None:
    """O CNJ que a busca não acha é resposta (sem motivo) e não é pedido de novo; ``conexao`` é passageira."""
    trf1 = jus.scraper("trf1", sleep_time=0)
    _registrar(CNJ_SEM_RESULTADO)
    _registrar(CNJ_PAGINADO)
    _registrar(CNJ_NORMAL, requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=CNJ_NORMAL):
        primeira = trf1.cpopg(CNJS, retomada=pasta)
    assert primeira["motivo_falha"].tolist() == [None, None, "conexao"]

    responses.reset()
    _registrar(CNJ_NORMAL)
    segunda = trf1.cpopg(CNJS, retomada=pasta)

    assert _buscados() == [NUMEROS[CNJ_NORMAL]]
    assert segunda["motivo_falha"].tolist() == [None, None, None]
    assert segunda["processo"].tolist()[1:] == [NUMEROS[CNJ_PAGINADO], NUMEROS[CNJ_NORMAL]]


@responses.activate
def test_outra_lista_e_recusada_antes_de_pedir(tmp_path) -> None:
    trf1 = jus.scraper("trf1", sleep_time=0)
    for cnj in CNJS:
        _registrar(cnj)
    pasta = tmp_path / "retomada"
    trf1.cpopg(CNJS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="id_cnj"):
        trf1.cpopg(CNJS[::-1], retomada=pasta)
    assert not responses.calls


@responses.activate
def test_download_devolve_a_pasta_que_o_parse_le(tmp_path) -> None:
    """``cpopg_download`` grava a linha do ``cpopg``; a mesma pasta serve ao ``cpopg`` sem pedir nada."""
    trf1 = jus.scraper("trf1", sleep_time=0)
    for cnj in CNJS:
        _registrar(cnj)
    pasta = trf1.cpopg_download(CNJS, retomada=tmp_path / "retomada")
    assert pasta == str(tmp_path / "retomada")
    lida = trf1.cpopg_parse(pasta)
    responses.reset()

    pd.testing.assert_frame_equal(trf1.cpopg(CNJS, retomada=pasta), lida)
    assert not responses.calls
    assert lida["id_cnj"].tolist() == CNJS
    assert len(lida["movimentacoes"][1]) == 55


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

    assert _buscados() == [NUMEROS[CNJ_PAGINADO]]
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
