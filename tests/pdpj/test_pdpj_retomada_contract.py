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

from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.core.exceptions import PastaRecusadaError
from tests.pdpj._pdpj_retomada_contract import PROCESSOS, raspador_pdpj, registrar_texto


@pytest.fixture
def pdpj():
    return raspador_pdpj()


def test_retomada_com_um_cnj_so_levanta(pdpj, tmp_path):
    with pytest.raises(TypeError, match="lista de CNJs"):
        pdpj.existe(PROCESSOS[0], retomada=tmp_path)


def _documentos_pedidos() -> list[str]:
    return [str(chamada.request.url).rsplit("/", 2)[1] for chamada in responses.calls]


@responses.activate
def test_download_documents_retoma_por_processo(pdpj, tmp_path):
    docs = pd.DataFrame([
        {"processo": PROCESSOS[0], "numero_processo": PROCESSOS[0], "id_documento": "a"},
        {"processo": PROCESSOS[0], "numero_processo": PROCESSOS[0], "id_documento": "b"},
        {"processo": PROCESSOS[1], "numero_processo": PROCESSOS[1], "id_documento": "c"},
    ])
    registrar_texto(PROCESSOS[0], "a")
    registrar_texto(PROCESSOS[0], "b")
    registrar_texto(PROCESSOS[1], "c", requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="documento c: conexao"):
        primeira = pdpj.download_documents(docs, retomada=pasta)
    assert primeira["texto"].tolist()[:2] == ["conteudo", "conteudo"]

    responses.reset()
    registrar_texto(PROCESSOS[1], "c")
    segunda = pdpj.download_documents(docs, retomada=pasta)

    assert _documentos_pedidos() == ["c"]
    assert segunda["texto"].tolist() == ["conteudo"] * 3
    with pytest.raises(PastaRecusadaError, match="documentos"):
        pdpj.download_documents(docs.iloc[::-1], retomada=pasta)


@pytest.mark.parametrize("com_passageira", [False, True])
@pytest.mark.parametrize(
    ("resposta", "motivo"),
    [
        ({"status": 404, "json": {"message": "Não foram encontrados registros"}}, "nao_encontrado"),
        (
            {"status": 404, "json": {"message": "Processo informado não existe no ambiente consultado."}},
            "nao_encontrado",
        ),
        ({"status": 400, "json": {"message": "Filtro Id do Documento inválido"}}, "entrada_invalida"),
    ],
)
@responses.activate
def test_falha_definitiva_so_sai_da_retomada_sem_falha_passageira_no_processo(
    pdpj, tmp_path, resposta, motivo, com_passageira
):
    """O processo com um documento que não vem não é pedido de novo, salvo se outro documento dele pode vir."""
    docs = pd.DataFrame([
        {"processo": PROCESSOS[0], "numero_processo": PROCESSOS[0], "id_documento": id_documento}
        for id_documento in ("a", "b")
    ])
    url_a = f"{BASE_URL}/processos/{PROCESSOS[0]}/documentos/a/texto"
    responses.add(responses.GET, url_a, **resposta)
    registrar_texto(PROCESSOS[0], "b", requests.ConnectionError("caiu") if com_passageira else "conteudo")
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"documento a.*: {motivo}"):
        pdpj.download_documents(docs, retomada=pasta)

    responses.reset()
    responses.add(responses.GET, url_a, **resposta)
    registrar_texto(PROCESSOS[0], "b")
    with pytest.warns(UserWarning, match=f"documento a.*: {motivo}"):
        segunda = pdpj.download_documents(docs, retomada=pasta)

    assert _documentos_pedidos() == (["a", "b"] if com_passageira else [])
    assert segunda["texto"].tolist() == [None, "conteudo"]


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
    registrar_texto(PROCESSOS[2], "z")
    registrar_texto(PROCESSOS[0], "a")
    registrar_texto(PROCESSOS[1], "c", requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="documento c: conexao"):
        pdpj.download_documents(docs, retomada=pasta)
    arquivo = tmp_path / "docs.csv"
    docs.to_csv(arquivo, index=False)
    de_csv = pd.read_csv(arquivo, dtype=str)
    assert de_csv["processo"].isna().tolist() == [True, False, False]

    responses.reset()
    registrar_texto(PROCESSOS[1], "c")
    segunda = pdpj.download_documents(de_csv, retomada=pasta)

    assert _documentos_pedidos() == ["c"]
    assert segunda["id_documento"].tolist() == ["z", "a", "c"]
    assert segunda["texto"].tolist() == ["conteudo"] * 3
