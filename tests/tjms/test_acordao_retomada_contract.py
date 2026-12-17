"""Contrato da retomada em ``TJMSScraper.baixar_acordaos``: o laço de linhas comum (``baixar_em_lote``) com a pasta.

O mesmo laço serve ao ``baixar_acordaos_por_processo`` e ao ``baixar_sentencas``
do eSAJ e ao ``baixar_inteiros_teores`` do TSE; o TJMS fica como o caso
representativo, com as linhas reais do cjsg dele.
"""

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._helpers import PDF_FALSO, load_sample_bytes
from tests.tjms.test_acordao_contract import CD_FORO, GET_ARQUIVO, RECAPTCHA, _cjsg


def _registrar(cd_acordao, body=PDF_FALSO, content_type="application/pdf;charset=UTF-8"):
    responses.add(
        responses.GET,
        GET_ARQUIVO,
        body=body,
        content_type=content_type,
        match=[query_param_matcher({"cdAcordao": cd_acordao, "cdForo": CD_FORO, "casChecked": "true"})],
    )


def _pedidos() -> list[str]:
    return [parse_qs(urlparse(str(chamada.request.url)).query)["cdAcordao"][0] for chamada in responses.calls]


@pytest.fixture
def tjms(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjms", download_path=str(tmp_path / "pdfs"))


@pytest.fixture
def cjsg():
    """As duas linhas reais do cjsg, duas vezes, com códigos distintos: quatro acórdãos."""
    linhas = pd.concat([_cjsg(), _cjsg()], ignore_index=True)
    return linhas.assign(cd_acordao=[f"{codigo}{n}" for n, codigo in enumerate(linhas.cd_acordao)])


def _interromper(_request):
    raise KeyboardInterrupt


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tjms, cjsg, tmp_path):
    """O Ctrl-C sobe como veio, com a pasta numa nota; a chamada repetida pede só o que falta."""
    codigos = cjsg.cd_acordao.tolist()
    _registrar(codigos[0])
    _registrar(codigos[1])
    responses.add_callback(
        responses.GET,
        GET_ARQUIVO,
        callback=_interromper,
        match=[query_param_matcher({"cdAcordao": codigos[2], "cdForo": CD_FORO, "casChecked": "true"})],
    )
    pasta = tmp_path / "retomada"

    with pytest.raises(KeyboardInterrupt) as erro:
        tjms.baixar_acordaos(cjsg, retomada=pasta)
    assert any(str(pasta) in nota for nota in erro.value.__notes__)

    responses.reset()
    for codigo in codigos[2:]:
        _registrar(codigo)
    resultado = tjms.baixar_acordaos(cjsg, retomada=pasta)

    assert _pedidos() == codigos[2:]
    for codigo in codigos[:2]:
        _registrar(codigo)
    sem_pasta = tjms.baixar_acordaos(cjsg)
    pd.testing.assert_frame_equal(resultado, sem_pasta.reset_index(drop=True), check_dtype=False)


@responses.activate
def test_falha_definitiva_fica_e_a_passageira_e_pedida_de_novo(tjms, cjsg, tmp_path):
    """``entrada_invalida`` é definitiva; ``conexao`` e ``nao_pdf`` (o captcha passa), passageiras."""
    cjsg = cjsg.assign(cd_acordao=[cjsg.cd_acordao[0], "abc", *cjsg.cd_acordao[2:]])
    codigos = cjsg.cd_acordao.tolist()
    _registrar(codigos[0])
    _registrar(codigos[2], body=requests.ConnectionError("caiu"))
    _registrar(codigos[3], body=load_sample_bytes(*RECAPTCHA), content_type="text/html;charset=UTF-8")
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="entrada_invalida"):
        primeira = tjms.baixar_acordaos(cjsg, retomada=pasta)
    assert primeira["motivo_falha"].tolist() == [None, "entrada_invalida", "conexao", "nao_pdf"]

    responses.reset()
    _registrar(codigos[2])
    _registrar(codigos[3])
    with pytest.warns(UserWarning, match="entrada_invalida"):
        segunda = tjms.baixar_acordaos(cjsg, retomada=pasta)

    assert _pedidos() == codigos[2:]
    assert segunda["motivo_falha"].tolist() == [None, "entrada_invalida", None, None]
    assert Path(segunda["caminho_acordao"][2]).read_bytes() == PDF_FALSO


@responses.activate
def test_outra_tabela_e_recusada_antes_de_pedir(tjms, cjsg, tmp_path):
    for codigo in cjsg.cd_acordao:
        _registrar(codigo)
    pasta = tmp_path / "retomada"
    tjms.baixar_acordaos(cjsg, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="linhas"):
        tjms.baixar_acordaos(cjsg.iloc[::-1], retomada=pasta)
    assert not responses.calls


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
    responses.add_callback(
        responses.GET,
        GET_ARQUIVO,
        callback=_interromper,
        match=[query_param_matcher({"cdAcordao": codigos[2], "cdForo": CD_FORO, "casChecked": "true"})],
    )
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


@responses.activate
def test_completa_nao_pede_nada(tjms, cjsg, tmp_path):
    for codigo in cjsg.cd_acordao:
        _registrar(codigo)
    pasta = tmp_path / "retomada"
    primeira = tjms.baixar_acordaos(cjsg, retomada=pasta)
    responses.reset()

    pd.testing.assert_frame_equal(tjms.baixar_acordaos(cjsg, retomada=pasta), primeira)
    assert not responses.calls
