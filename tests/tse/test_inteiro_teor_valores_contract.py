"""Valores e tipos do lote de inteiro teor do TSE, além de ``test_inteiro_teor_contract``."""
from __future__ import annotations

import shutil

import pytest
import responses

import juscraper as jus
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts.tse.client import TSEScraper
from juscraper.courts.tse.download import INTEIRO_TEOR_URL, LimiteDeRequisicoesError
from tests._helpers import load_sample_bytes

PDF_PURO = load_sample_bytes("tse", "inteiro_teor/pdf_puro.bin")


@pytest.fixture(autouse=True)
def _intervalo_novo(monkeypatch):
    """O intervalo de inteiro teor é da classe: sem isto, um teste esperaria pelo pedido do anterior."""
    monkeypatch.setattr(TSEScraper, "_intervalo_inteiro_teor", IntervaloEntrePedidos())


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_lote_devolve_o_codigo_como_veio_em_coluna_object(tmp_path):
    responses.add(responses.GET, f"{INTEIRO_TEOR_URL}/2972172", body=PDF_PURO, content_type="application/pdf")

    df = jus.scraper("tse").baixar_inteiros_teores([2972172], diretorio=str(tmp_path))

    assert str(df["codigo_decisao"].dtype) == "object"
    assert df["codigo_decisao"].tolist() == [2972172]
    assert type(df["codigo_decisao"].iloc[0]) is int


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_lote_com_retomada_completa_volta_da_pasta_sem_pedido(tmp_path):
    """A pasta completa responde sozinha: sem o PDF no destino, a segunda chamada não pede nada.

    Hoje a tabela relida repete o ``caminho_inteiro_teor`` do PDF que não existe mais, sem ``motivo_falha``.
    O teste confere esse comportamento; se a retomada passar a conferir o arquivo, o esperado muda.
    """
    responses.add(responses.GET, f"{INTEIRO_TEOR_URL}/2972172", body=PDF_PURO, content_type="application/pdf")
    destino, pasta = tmp_path / "destino", tmp_path / "pasta"
    primeira = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)
    shutil.rmtree(destino)

    segunda = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)

    assert len(responses.calls) == 1
    assert segunda.to_dict("records") == primeira.to_dict("records")


@responses.activate
def test_excesso_de_requisicoes_diz_o_codigo(tmp_path):
    responses.add(
        responses.GET,
        f"{INTEIRO_TEOR_URL}/3522031",
        body=load_sample_bytes("tse", "inteiro_teor/excesso_requisicoes.txt"),
        content_type="text/plain;charset=UTF-8",
    )

    with pytest.raises(LimiteDeRequisicoesError) as erro:
        jus.scraper("tse").baixar_inteiro_teor(3522031, diretorio=str(tmp_path))

    assert erro.value.codigo_decisao == "3522031"
    assert str(erro.value).startswith("Decisão 3522031: o TSE recusou o pedido por excesso de requisições")
