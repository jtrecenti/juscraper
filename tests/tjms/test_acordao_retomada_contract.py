"""Contrato da retomada em ``TJMSScraper.baixar_acordaos``: o laço de linhas comum (``baixar_em_lote``) com a pasta.

O mesmo laço serve ao ``baixar_acordaos_por_processo`` e ao ``baixar_sentencas``
do eSAJ e ao ``baixar_inteiros_teores`` do TSE; o TJMS fica como o caso
representativo, com as linhas reais do cjsg dele.
"""

import logging
from pathlib import Path

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.tjms._acordao_contract import DIAGNOSTICO_RECAPTCHA, RECAPTCHA
from tests.tjms._acordao_retomada_contract import _cjsg_com_quatro_acordaos, _pedidos, _registrar


@pytest.fixture
def tjms(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjms", download_path=str(tmp_path / "pdfs"))


@pytest.fixture
def cjsg():
    return _cjsg_com_quatro_acordaos()


@responses.activate
def test_falha_definitiva_fica_e_a_passageira_e_pedida_de_novo(tjms, cjsg, tmp_path, caplog):
    """``entrada_invalida`` é definitiva; ``conexao`` e ``nao_pdf`` (o captcha passa), passageiras."""
    cjsg = cjsg.assign(cd_acordao=[cjsg.cd_acordao[0], "abc", *cjsg.cd_acordao[2:]])
    codigos = cjsg.cd_acordao.tolist()
    _registrar(codigos[0])
    _registrar(codigos[2], body=requests.ConnectionError("caiu"))
    _registrar(codigos[3], body=load_sample_bytes(*RECAPTCHA), content_type="text/html;charset=UTF-8")
    pasta = tmp_path / "retomada"
    caplog.set_level(logging.INFO)
    with pytest.warns(UserWarning, match="entrada_invalida"):
        primeira = tjms.baixar_acordaos(cjsg, retomada=pasta)
    assert primeira["motivo_falha"].tolist() == [None, "entrada_invalida", "conexao", "nao_pdf"]
    assert DIAGNOSTICO_RECAPTCHA in caplog.text  # o aviso traz só o motivo; o log, a mensagem

    responses.reset()
    _registrar(codigos[2])
    _registrar(codigos[3])
    with pytest.warns(UserWarning, match="entrada_invalida"):
        segunda = tjms.baixar_acordaos(cjsg, retomada=pasta)

    assert _pedidos() == codigos[2:]
    assert segunda["motivo_falha"].tolist() == [None, "entrada_invalida", None, None]
    assert Path(segunda["caminho_acordao"][2]).read_bytes() == PDF_FALSO


@responses.activate
def test_a_mesma_tabela_lida_de_csv_retoma_a_pasta_da_original(tjms, cjsg, tmp_path):
    """A tabela do cjsg gravada em CSV e lida de volta é a mesma busca: a retomada pede só o que falta.

    A célula vazia faz a coluna de códigos voltar como ``float`` (``3834193.0``),
    e o ``None`` como ``NaN``: cada célula entra na impressão das linhas por
    ``texto_da_celula``. A saída é a tabela desta chamada, com os tipos dela,
    e não as linhas da primeira sessão misturadas às desta.
    """
    cjsg = cjsg.assign(cd_acordao=[*cjsg.cd_acordao[:3], None])
    codigos = cjsg.cd_acordao.tolist()
    _registrar(codigos[0])
    _registrar(codigos[1])
    _registrar(codigos[2], body=KeyboardInterrupt())
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        tjms.baixar_acordaos(cjsg, retomada=pasta)
    arquivo = tmp_path / "cjsg.csv"
    cjsg.to_csv(arquivo, index=False)
    de_csv = pd.read_csv(arquivo)
    assert de_csv["cd_acordao"].dtype == "float64"

    responses.reset()
    _registrar(codigos[2])
    with pytest.warns(UserWarning, match="entrada_invalida"):
        segunda = tjms.baixar_acordaos(de_csv, retomada=pasta)

    assert _pedidos() == [codigos[2]]
    assert segunda["motivo_falha"].tolist() == [None, None, None, "entrada_invalida"]
    # As colunas dos códigos ficam como o CSV as leu, sem o texto da primeira sessão no meio dos números.
    pd.testing.assert_frame_equal(segunda[["cd_acordao", "cd_foro"]], de_csv[["cd_acordao", "cd_foro"]])
