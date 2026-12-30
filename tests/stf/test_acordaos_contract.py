"""Contratos offline do PDF dos acórdãos do STF, o ``baixar_acordaos``."""

from __future__ import annotations

import warnings
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import EntradaInvalidaError
from juscraper.core.waf import WAF_COOKIE
from juscraper.courts.stf.acordaos import endereco_e_nome
from juscraper.courts.stf.pecas import VISUALIZADOR_URL
from tests.stf._pecas import PDF, registrar_desafio

pytestmark = pytest.mark.usefixtures("pausas")

BASE = "https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp"
HC = f"{BASE}?numero=29729&classe=HC"
AGR = f"{BASE}?numero=312&classe=ACO-AgR"
MONOCRATICA = "http://portal.stf.jus.br/processos/downloadPeca.asp?id=15387894787&ext=.pdf"


def _no_servidor(doc_id: str) -> str:
    return f"https://redir.stf.jus.br/paginadorpub/paginador.jsp?docTP=AC&docID={doc_id}"


def _registrar_redirecionamento(url: str, doc_id: str) -> None:
    """O portal leva o endereço da busca ao servidor de PDFs, como em 27/12/2026."""
    responses.add(responses.GET, url, status=302, headers={"Location": _no_servidor(doc_id)})


def _registrar_pdf(url: str, doc_id: str) -> None:
    _registrar_redirecionamento(url, doc_id)
    responses.add(responses.GET, _no_servidor(doc_id), body=PDF, content_type="application/pdf")


@pytest.fixture
def token(mocker):
    """O cookie do WAF sem navegador."""
    return mocker.patch("juscraper.courts.stf.client.obter_waf_token", return_value="token-novo")


@pytest.mark.parametrize(("consulta", "nome"), [
    ("numero=29729&classe=HC", "HC_29729.pdf"),
    ("idDocumento=784815439", "784815439.pdf"),
    ("numero=470&subclasse=5576", "subclasse-5576_470.pdf"),
    ("numero=70&classe=AP-recebimento+da+queixa", "AP-recebimento-da-queixa_70-181ad676.pdf"),
    ("numero=70&classe=..%2F..%2FAP", "-AP_70-ea75f290.pdf"),
])
def test_o_nome_do_pdf_sai_do_endereco(consulta, nome):
    assert endereco_e_nome(f"{BASE}?{consulta}") == (f"{BASE}?{consulta}", nome)


@pytest.mark.parametrize(("um", "outro"), [("AP.x", "AP-x"), ("AP-quest%E3o", "AP-quest%F5o"), ("RE", "re")])
def test_enderecos_diferentes_nao_dividem_o_arquivo(um, outro):
    nomes = {endereco_e_nome(f"{BASE}?numero=1&classe={classe}")[1].casefold() for classe in (um, outro)}
    assert len(nomes) == 2


@pytest.mark.parametrize("url", [
    None, 5, "https://[x", float("nan"), "",
    MONOCRATICA, BASE, f"{BASE}?numero=1", f"{BASE}?numero=1&numero=2&classe=HC",
    f"{BASE}?numero=1&classe=HC&outro=2", "https://exemplo.com/jurisprudencia/obterInteiroTeor.asp?idDocumento=1",
])
def test_endereco_que_nao_e_de_acordao_e_recusado(url):
    with pytest.raises(EntradaInvalidaError, match="decisao_texto"):
        endereco_e_nome(url)


@responses.activate
def test_desafio_do_waf_renova_o_cookie_uma_vez_e_ele_vale_para_o_lote(token, tmp_path):
    _registrar_redirecionamento(HC, "582589")
    registrar_desafio(_no_servidor("582589"))
    _registrar_pdf(HC, "582589")
    _registrar_pdf(AGR, "388706")

    df = jus.scraper("stf").baixar_acordaos(pd.DataFrame({"inteiro_teor_url": [HC, AGR]}), tmp_path)

    token.assert_called_once_with(VISUALIZADOR_URL, tribunal="STF")
    assert df["motivo_falha"].isna().all()
    assert df["caminho_acordao"].tolist() == [
        str(tmp_path / "acordaos" / nome) for nome in ("HC_29729.pdf", "ACO-AgR_312.pdf")
    ]
    assert Path(df["caminho_acordao"].iloc[0]).read_bytes() == PDF
    # O cookie é do servidor dos PDFs, e não vai ao portal.
    com_cookie = [call.request.url for call in responses.calls if WAF_COOKIE in call.request.headers.get("Cookie", "")]
    assert com_cookie == [_no_servidor("582589"), _no_servidor("388706")]


@responses.activate
def test_pdf_ja_baixado_nao_e_pedido_de_novo(tmp_path):
    _registrar_pdf(HC, "582589")
    stf = jus.scraper("stf", download_path=str(tmp_path))

    tabela = pd.DataFrame({"inteiro_teor_url": [HC]})

    for _ in range(2):
        assert stf.baixar_acordaos(tabela)["caminho_acordao"].tolist() == [str(tmp_path / "acordaos" / "HC_29729.pdf")]
    assert len(responses.calls) == 2  # o portal e o servidor dos PDFs, uma vez cada


@responses.activate
def test_resposta_sem_pdf_nao_grava(tmp_path):
    """O processo que não existe responde HTTP 200 com a página de erro do portal (27/12/2026)."""
    responses.add(responses.GET, HC, body="<title>Supremo Tribunal Federal</title>", content_type="text/html")

    with pytest.warns(UserWarning, match=r"1 download\(s\) de inteiro teor"):
        df = jus.scraper("stf").baixar_acordaos(pd.DataFrame({"inteiro_teor_url": [HC]}), tmp_path)

    assert df["motivo_falha"].tolist() == ["nao_pdf"]
    assert list(tmp_path.rglob("*")) == []


@responses.activate
def test_a_falha_de_uma_linha_nao_para_o_lote(tmp_path):
    responses.add(responses.GET, HC, status=404)
    _registrar_pdf(AGR, "388706")
    tabela = pd.DataFrame({"inteiro_teor_url": [MONOCRATICA, HC, AGR]})

    with pytest.warns(UserWarning, match=r"2 download\(s\) de inteiro teor"):
        df = jus.scraper("stf").baixar_acordaos(tabela, tmp_path)

    assert df["motivo_falha"].where(df["motivo_falha"].notna(), None).tolist() == ["entrada_invalida", "http_404", None]
    assert df["caminho_acordao"].notna().tolist() == [False, False, True]


@responses.activate
def test_retomada_pede_so_o_que_falta(token, tmp_path):
    _registrar_pdf(HC, "582589")
    _registrar_redirecionamento(AGR, "388706")
    registrar_desafio(_no_servidor("388706"))
    tabela = pd.DataFrame({"inteiro_teor_url": [HC, AGR, f"{BASE}?idDocumento=1"]})
    with pytest.raises(ColetaParcialError):
        jus.scraper("stf").baixar_acordaos(tabela, tmp_path / "pdfs", retomada=tmp_path / "pasta")
    token.assert_called_once()

    responses.reset()
    _registrar_pdf(AGR, "388706")
    _registrar_pdf(f"{BASE}?idDocumento=1", "1")
    df = jus.scraper("stf").baixar_acordaos(tabela, tmp_path / "pdfs", retomada=tmp_path / "pasta")

    assert df["caminho_acordao"].notna().all()
    assert HC not in [call.request.url for call in responses.calls]


@responses.activate
def test_acordaos_com_o_mesmo_endereco_saem_com_aviso(tmp_path):
    """Os três ACO 312 AgR (1983, 2003 e 2007) têm o mesmo endereço, que dá o PDF do de 2003 (27/12/2026)."""
    _registrar_pdf(AGR, "388706")
    _registrar_pdf(HC, "582589")
    ids = ["sjur4781", "sjur7564", "sjur35109", "sjur1"]
    tabela = pd.DataFrame({"id": ids, "inteiro_teor_url": [AGR, AGR, AGR, HC]})

    with pytest.warns(UserWarning, match=r"3 acórdãos dividem .*\(numero=312&classe=ACO-AgR\)"):
        df = jus.scraper("stf").baixar_acordaos(tabela, tmp_path)

    assert df["caminho_acordao"].nunique() == 2
    assert len(responses.calls) == 4


@responses.activate
def test_a_mesma_linha_duas_vezes_nao_avisa(tmp_path):
    _registrar_pdf(AGR, "388706")

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("stf").baixar_acordaos(
            pd.DataFrame({"id": ["sjur4781"] * 2, "inteiro_teor_url": [AGR] * 2}), tmp_path
        )

    assert avisos == []


def test_valor_invalido_repetido_nao_derruba_o_lote(tmp_path):
    with pytest.warns(UserWarning, match=r"2 download\(s\) de inteiro teor") as avisos:
        df = jus.scraper("stf").baixar_acordaos(
            pd.DataFrame({"id": ["a", "b"], "inteiro_teor_url": ["https://[x"] * 2}), tmp_path
        )

    assert df["motivo_falha"].tolist() == ["entrada_invalida"] * 2
    assert not [aviso for aviso in avisos if "dividem" in str(aviso.message)]


def test_tabela_vazia_sai_vazia():
    df = jus.scraper("stf").baixar_acordaos(pd.DataFrame())

    assert list(df.columns) == ["caminho_acordao", "motivo_falha"]
