"""Contrato da retomada em ``TJMSScraper.baixar_acordaos``: o laço de linhas comum (``baixar_em_lote``) com a pasta.

O mesmo laço serve ao ``baixar_acordaos_por_processo`` e ao ``baixar_sentencas``
do eSAJ e ao ``baixar_inteiros_teores`` do TSE; o TJMS fica como o caso
representativo, com as linhas reais do cjsg dele.
"""

import logging
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._helpers import PDF_FALSO, LoteRetomavel, load_sample_bytes
from tests.tjms.test_acordao_contract import CD_FORO, DIAGNOSTICO_RECAPTCHA, GET_ARQUIVO, RECAPTCHA, _cjsg


def _registrar(cd_acordao, body=PDF_FALSO, content_type="application/pdf;charset=UTF-8"):
    """O PDF do acórdão; com uma exceção no ``body``, o pedido dele a levanta."""
    match = [query_param_matcher({"cdAcordao": cd_acordao, "cdForo": CD_FORO, "casChecked": "true"})]
    if isinstance(body, BaseException):
        responses.add_callback(responses.GET, GET_ARQUIVO, callback=levantar(body), match=match)
    else:
        responses.add(responses.GET, GET_ARQUIVO, body=body, content_type=content_type, match=match)


def _pedidos() -> list[str]:
    return [parse_qs(urlparse(str(chamada.request.url)).query)["cdAcordao"][0] for chamada in responses.calls]


@pytest.fixture
def tjms(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjms", download_path=str(tmp_path / "pdfs"))


@pytest.fixture
def cjsg():
    return _cjsg_com_quatro_acordaos()


def _cjsg_com_quatro_acordaos():
    """As duas linhas reais do cjsg, duas vezes, com códigos distintos: quatro acórdãos."""
    linhas = pd.concat([_cjsg(), _cjsg()], ignore_index=True)
    return linhas.assign(cd_acordao=[f"{codigo}{n}" for n, codigo in enumerate(linhas.cd_acordao)])


def lote_retomavel(tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``baixar_acordaos`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``).

    Os itens são os códigos dos acórdãos; a tabela do cjsg vai com as linhas na ordem deles.
    """
    tjms = jus.scraper("tjms", download_path=str(tmp_path / "pdfs"))
    por_codigo = _cjsg_com_quatro_acordaos().set_index("cd_acordao", drop=False)

    def consultar(codigos: list[str], pasta: Path | None) -> pd.DataFrame:
        return tjms.baixar_acordaos(por_codigo.loc[codigos].reset_index(drop=True), retomada=pasta)

    def conferir(lida: pd.DataFrame) -> None:
        assert all(Path(caminho).read_bytes() == PDF_FALSO for caminho in lida["caminho_acordao"])

    return LoteRetomavel(
        por_codigo.index.tolist(), _registrar, _pedidos, consultar,
        recusa="linhas", conferir=conferir, chave="cd_acordao",
    )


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
