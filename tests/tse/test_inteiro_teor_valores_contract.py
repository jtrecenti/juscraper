"""Valores e tipos do lote de inteiro teor do TSE, além de ``test_inteiro_teor_contract``."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.courts.tse.download import LimiteDeRequisicoesError
from tests._baixar_um import baixar_um
from tests._helpers import load_sample_bytes
from tests.tse._inteiro_teor_contract import PDF_PURO, TEXTO, _registrar


@responses.activate
def test_lote_devolve_o_codigo_como_veio_em_coluna_object(tmp_path):
    _registrar("2972172", PDF_PURO)

    df = jus.scraper("tse").baixar_inteiros_teores([2972172], diretorio=str(tmp_path))

    assert str(df["codigo_decisao"].dtype) == "object"
    assert df["codigo_decisao"].tolist() == [2972172]
    assert type(df["codigo_decisao"].iloc[0]) is int


@responses.activate
def test_lote_com_retomada_completa_volta_da_pasta_sem_pedido(tmp_path):
    """A pasta completa, com o PDF ainda no destino, responde sozinha: a segunda chamada não pede nada."""
    _registrar("2972172", PDF_PURO)
    destino, pasta = tmp_path / "destino", tmp_path / "pasta"
    primeira = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)

    segunda = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)

    assert len(responses.calls) == 1
    assert segunda.to_dict("records") == primeira.to_dict("records")


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_retomada_baixa_de_novo_o_pdf_apagado_do_destino(tmp_path):
    """O PDF gravado na pasta, mas apagado do destino, é pedido de novo, e o caminho devolvido existe."""
    _registrar("2972172", PDF_PURO)
    destino, pasta = tmp_path / "destino", tmp_path / "pasta"
    primeira = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)
    shutil.rmtree(destino)

    segunda = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)

    assert len(responses.calls) == 2
    assert segunda.to_dict("records") == primeira.to_dict("records")
    assert Path(segunda["caminho_inteiro_teor"].iloc[0]).read_bytes() == PDF_PURO


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_retomada_baixa_de_novo_o_pdf_vazio_no_destino(tmp_path):
    """O PDF que ficou vazio no destino conta como faltando, como no download avulso."""
    _registrar("2972172", PDF_PURO)
    destino, pasta = tmp_path / "destino", tmp_path / "pasta"
    primeira = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)
    Path(primeira["caminho_inteiro_teor"].iloc[0]).write_bytes(b"")

    jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)

    assert len(responses.calls) == 2
    assert Path(primeira["caminho_inteiro_teor"].iloc[0]).read_bytes() == PDF_PURO


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_retomada_com_o_pdf_apagado_que_falha_sai_sem_caminho(tmp_path):
    """O pedido de novo do PDF apagado que volta sem PDF sai como falha, e não com o caminho que não existe."""
    _registrar("2972172", PDF_PURO)
    destino, pasta = tmp_path / "destino", tmp_path / "pasta"
    jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)
    shutil.rmtree(destino)
    responses.reset()
    _registrar("2972172", load_sample_bytes("tse", "inteiro_teor/excesso_requisicoes.txt"), TEXTO)

    with pytest.warns(UserWarning, match="limite_de_requisicoes"):
        segunda = jus.scraper("tse").baixar_inteiros_teores([2972172], destino, retomada=pasta)

    assert segunda[["caminho_inteiro_teor", "motivo_falha"]].to_dict("records") == [
        {"caminho_inteiro_teor": None, "motivo_falha": "limite_de_requisicoes"}
    ]


@responses.activate
def test_excesso_de_requisicoes_diz_o_codigo(tmp_path):
    _registrar("3522031", load_sample_bytes("tse", "inteiro_teor/excesso_requisicoes.txt"), TEXTO)

    with pytest.raises(LimiteDeRequisicoesError) as erro:
        baixar_um(jus.scraper("tse").baixar_inteiros_teores, str(tmp_path), codigo_decisao=3522031)

    assert erro.value.codigo_decisao == "3522031"
    assert str(erro.value).startswith("Decisão 3522031: o TSE recusou o pedido por excesso de requisições")
