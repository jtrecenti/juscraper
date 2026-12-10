"""Contrato da retomada no PDPJ: as consultas por processo e o ``download_documents`` (unidade ``item``).

As consultas por processo (``cpopg``, ``documentos``, ``movimentos``,
``partes``, ``existe`` com lista) passam pelo mesmo ``_coletar_por_processo``;
o ``documentos`` fica como o caso representativo. No ``download_documents``,
o item é o processo, com os documentos dele.
"""
from __future__ import annotations

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from tests._helpers import load_sample

FAKE_TOKEN = (
    "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
    "eyJzdWIiOiJ0ZXN0IiwiZXhwIjo5OTk5OTk5OTk5LCJpYXQiOjE3MDAwMDAwMDB9."
)
PROCESSOS = ["10029886420194014100", "00000011120248260100", "00000022220248260100"]


@pytest.fixture
def pdpj():
    scraper = jus.scraper("pdpj", sleep_time=0)
    scraper.auth(FAKE_TOKEN)
    return scraper


def _documentos(processo: str, *, status: int = 200, body: str | Exception | None = None) -> None:
    corpo = load_sample("pdpj", "documentos/lista_normal.json") if body is None else body
    responses.add(responses.GET, f"{BASE_URL}/processos/{processo}/documentos", body=corpo, status=status,
                  content_type="application/json")


def _pedidos() -> list[str]:
    return [str(chamada.request.url).split("/processos/")[1].split("/")[0] for chamada in responses.calls]


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(pdpj, tmp_path):
    """O 3º processo derruba o lote (exceção fora das falhas por linha); a retomada pede só ele."""
    _documentos(PROCESSOS[0])
    _documentos(PROCESSOS[1], status=404)
    _documentos(PROCESSOS[2], body=RuntimeError("queda do raspador"))
    pasta = tmp_path / "retomada"

    with pytest.raises(ColetaParcialError) as erro:
        pdpj.documentos(PROCESSOS, retomada=pasta)
    assert isinstance(erro.value.__cause__, RuntimeError)
    assert list(dict.fromkeys(erro.value.resultado["processo"])) == PROCESSOS[:2]

    responses.reset()
    _documentos(PROCESSOS[2])
    with pytest.warns(UserWarning, match="nao_encontrado"):
        resultado = pdpj.documentos(PROCESSOS, retomada=pasta)
    assert _pedidos() == [PROCESSOS[2]]

    _documentos(PROCESSOS[0])
    _documentos(PROCESSOS[1], status=404)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        sem_pasta = pdpj.documentos(PROCESSOS)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)


@responses.activate
def test_falha_passageira_e_pedida_de_novo_e_a_definitiva_nao(pdpj, tmp_path):
    _documentos(PROCESSOS[0])
    _documentos(PROCESSOS[1], status=404)
    _documentos(PROCESSOS[2], body=requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="conexao"):
        pdpj.documentos(PROCESSOS, retomada=pasta)

    responses.reset()
    _documentos(PROCESSOS[2])
    with pytest.warns(UserWarning, match="nao_encontrado") as avisos:
        segunda = pdpj.documentos(PROCESSOS, retomada=pasta)

    assert _pedidos() == [PROCESSOS[2]]
    assert "conexao" not in str(avisos[0].message)
    motivos = {p: m for p, m in zip(segunda["processo"], segunda["motivo_falha"], strict=True) if isinstance(m, str)}
    assert motivos == {PROCESSOS[1]: "nao_encontrado"}


@responses.activate
def test_outra_lista_e_recusada_antes_de_pedir(pdpj, tmp_path):
    for processo in PROCESSOS:
        _documentos(processo)
    pasta = tmp_path / "retomada"
    pdpj.documentos(PROCESSOS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="id_cnj"):
        pdpj.documentos(PROCESSOS[::-1], retomada=pasta)
    assert not responses.calls


def test_retomada_com_um_cnj_so_levanta(pdpj, tmp_path):
    with pytest.raises(TypeError, match="lista de CNJs"):
        pdpj.existe(PROCESSOS[0], retomada=tmp_path)


def _texto(processo: str, documento: str, body: str | Exception = "conteudo") -> None:
    responses.add(responses.GET, f"{BASE_URL}/processos/{processo}/documentos/{documento}/texto", body=body,
                  content_type="text/plain")


def _documentos_pedidos() -> list[str]:
    return [str(chamada.request.url).rsplit("/", 2)[1] for chamada in responses.calls]


@responses.activate
def test_download_documents_retoma_por_processo(pdpj, tmp_path):
    docs = pd.DataFrame([
        {"processo": PROCESSOS[0], "numero_processo": PROCESSOS[0], "id_documento": "a"},
        {"processo": PROCESSOS[0], "numero_processo": PROCESSOS[0], "id_documento": "b"},
        {"processo": PROCESSOS[1], "numero_processo": PROCESSOS[1], "id_documento": "c"},
    ])
    _texto(PROCESSOS[0], "a")
    _texto(PROCESSOS[0], "b")
    _texto(PROCESSOS[1], "c", requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="documento c: conexao"):
        primeira = pdpj.download_documents(docs, retomada=pasta)
    assert primeira["texto"].tolist()[:2] == ["conteudo", "conteudo"]

    responses.reset()
    _texto(PROCESSOS[1], "c")
    segunda = pdpj.download_documents(docs, retomada=pasta)

    assert _documentos_pedidos() == ["c"]
    assert segunda["texto"].tolist() == ["conteudo"] * 3
    with pytest.raises(PastaRecusadaError, match="documentos"):
        pdpj.download_documents(docs.iloc[::-1], retomada=pasta)


@responses.activate
def test_download_documents_com_a_tabela_lida_de_csv_retoma_os_mesmos_processos(pdpj, tmp_path):
    """O ``processo`` em branco volta de CSV como ``NaN``: é a mesma busca e o mesmo item, e não some do lote.

    Os itens se agrupam pelo processo lido por ``texto_da_celula``, o mesmo da
    identidade da pasta; agrupados pelo valor cru, o ``NaN`` saía do lote e os
    itens seguintes mudavam de posição.
    """
    docs = pd.DataFrame([
        {"processo": "", "numero_processo": PROCESSOS[2], "id_documento": "z"},
        {"processo": PROCESSOS[0], "numero_processo": PROCESSOS[0], "id_documento": "a"},
        {"processo": PROCESSOS[1], "numero_processo": PROCESSOS[1], "id_documento": "c"},
    ])
    _texto(PROCESSOS[2], "z")
    _texto(PROCESSOS[0], "a")
    _texto(PROCESSOS[1], "c", requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="documento c: conexao"):
        pdpj.download_documents(docs, retomada=pasta)
    arquivo = tmp_path / "docs.csv"
    docs.to_csv(arquivo, index=False)
    de_csv = pd.read_csv(arquivo, dtype=str)
    assert de_csv["processo"].isna().tolist() == [True, False, False]

    responses.reset()
    _texto(PROCESSOS[1], "c")
    segunda = pdpj.download_documents(de_csv, retomada=pasta)

    assert _documentos_pedidos() == ["c"]
    assert segunda["id_documento"].tolist() == ["z", "a", "c"]
    assert segunda["texto"].tolist() == ["conteudo"] * 3
