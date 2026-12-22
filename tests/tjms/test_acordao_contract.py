"""Contratos offline de ``TJMSScraper.baixar_acordao`` e ``baixar_acordaos`` (#466).

O código é o de :mod:`juscraper.courts._esaj.acordao_cjsg`, que o TJCE também
usa; validação dos códigos, erros de rede e colunas exigidas estão em
``tests/tjce/test_acordao_contract.py``. Aqui fica o que é do TJMS: a URL do
tribunal e as linhas reais do cjsg dele (``samples/cjsg/single_page.html``).

O pedido leva ``casChecked=true`` (ver o módulo; a página que o TJMS serve sem
ele está em ``tests/_esaj/test_capture_getarquivo_nao_pdf.py``). O corpo do PDF é
:data:`PDF_FALSO`, porque o método só confere o prefixo ``%PDF-``. A resposta
que não é PDF é a página real de reCAPTCHA que a mesma rota devolve no TJAC
(``tests/tjac/samples/acordao/getarquivo_recaptcha.html``) e a de desvio ao login
do CAS que o próprio TJMS serve sem ``casChecked`` (``samples/acordao/getarquivo_sem_caschecked.html``).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.download import MARCA_DO_CAS, MARCA_DO_RECAPTCHA, PAGINAS_NO_LUGAR_DO_PDF
from juscraper.courts._esaj.parse import cjsg_parse_single_page
from juscraper.courts._esaj.pasta import DocumentoNaoPdfError
from tests._helpers import PDF_FALSO, load_sample_bytes, params_enviados

GET_ARQUIVO = "https://esaj.tjms.jus.br/cjsg/getArquivo.do"
CD_ACORDAO, CD_FORO = "122903", "0"
RECAPTCHA = ("tjac", "acordao/getarquivo_recaptcha.html")
SEM_CASCHECKED = ("tjms", "acordao/getarquivo_sem_caschecked.html")
DIAGNOSTICO_RECAPTCHA = PAGINAS_NO_LUGAR_DO_PDF[MARCA_DO_RECAPTCHA]
DIAGNOSTICO_CAS = PAGINAS_NO_LUGAR_DO_PDF[MARCA_DO_CAS]


def _cjsg():
    """A tabela como ``cjsg()`` a devolve: o embrulho público troca o ausente por ``None``."""
    caminho = Path(__file__).parent / "samples/cjsg/single_page.html"
    return _texto_ausente_como_none(cjsg_parse_single_page(str(caminho)))


def _registrar(cd_acordao=CD_ACORDAO, body=PDF_FALSO, content_type="application/pdf;charset=UTF-8"):
    responses.add(
        responses.GET,
        GET_ARQUIVO,
        body=body,
        content_type=content_type,
        match=[query_param_matcher({"cdAcordao": cd_acordao, "cdForo": CD_FORO, "casChecked": "true"})],
    )


@pytest.fixture
def tjms(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjms", download_path=str(tmp_path))


def test_cjsg_traz_cd_acordao_e_cd_foro():
    linha = _cjsg().iloc[0]

    assert (linha.cd_acordao, linha.cd_foro) == (CD_ACORDAO, CD_FORO)


@responses.activate
def test_baixar_acordao_grava_o_pdf_de_get_arquivo(tjms, tmp_path):
    _registrar()
    linha = _cjsg().iloc[0]

    caminho = tjms.baixar_acordao(linha.cd_acordao, linha.cd_foro, diretorio=str(tmp_path / "destino"))

    assert caminho == str(tmp_path / "destino" / "acordaos" / f"{CD_ACORDAO}.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    (chamada,) = responses.calls
    assert params_enviados(chamada.request) == {"cdAcordao": CD_ACORDAO, "cdForo": CD_FORO, "casChecked": "true"}


@responses.activate
def test_baixar_acordao_recusa_pagina_de_captcha(tjms, tmp_path):
    _registrar(body=load_sample_bytes(*RECAPTCHA), content_type="text/html;charset=UTF-8")

    with pytest.raises(DocumentoNaoPdfError, match="nada foi gravado") as erro:
        tjms.baixar_acordao(CD_ACORDAO, CD_FORO)

    assert erro.value.motivo == "nao_pdf"
    assert DIAGNOSTICO_RECAPTCHA in str(erro.value)
    assert "Consulta de Jurisprudência" not in str(erro.value)  # o título da página engana
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_baixar_acordao_diz_que_o_esaj_desviou_para_o_login_do_cas(tjms, tmp_path):
    """A página do CAS não tem ``<title>``; antes a mensagem mostrava só o ``<!-- Nodo 3 -->`` do servidor."""
    _registrar(body=load_sample_bytes(*SEM_CASCHECKED), content_type="text/html;charset=UTF-8")

    with pytest.raises(DocumentoNaoPdfError, match="nada foi gravado") as erro:
        tjms.baixar_acordao(CD_ACORDAO, CD_FORO)

    assert erro.value.motivo == "nao_pdf"
    assert str(erro.value) == (
        f"Documento {CD_ACORDAO}: getArquivo.do respondeu 'text/html;charset=UTF-8' sem PDF: "
        f"{DIAGNOSTICO_CAS}; nada foi gravado."
    )
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_baixar_acordaos_por_linha_com_falhas_num_aviso(tjms, tmp_path):
    cjsg = _cjsg()
    _registrar()
    _registrar(cjsg.iloc[1].cd_acordao, body=load_sample_bytes(*RECAPTCHA), content_type="text/html;charset=UTF-8")

    with pytest.warns(UserWarning, match=f"{cjsg.iloc[1].processo}: nao_pdf"):
        resultado = tjms.baixar_acordaos(cjsg)

    assert list(resultado.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert resultado["caminho_acordao"].tolist() == [str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf"), None]
    assert resultado["motivo_falha"].tolist() == [None, "nao_pdf"]
    pd.testing.assert_frame_equal(resultado[cjsg.columns], cjsg)


@responses.activate
def test_aviso_da_linha_sem_processo_cita_o_cd_acordao(tjms):
    """A célula ``NaN`` do processo (tabela lida de CSV) não vira "nan" no aviso; o ``float`` inteiro sai sem ``.0``."""
    _registrar(body=load_sample_bytes(*RECAPTCHA), content_type="text/html;charset=UTF-8")
    cjsg = pd.DataFrame({"processo": [float("nan")], "cd_acordao": [float(CD_ACORDAO)], "cd_foro": [float(CD_FORO)]})

    with pytest.warns(UserWarning, match=f"Falhas: {CD_ACORDAO}: nao_pdf") as avisos:
        tjms.baixar_acordaos(cjsg)

    assert "nan" not in str(avisos[0].message)


def _cjsg_de_csv(pasta: Path) -> pd.DataFrame:
    """A tabela do cjsg gravada em CSV e lida de volta, com a segunda linha sem processo nem código."""
    arquivo = pasta / "cjsg.csv"
    pd.DataFrame(
        {"processo": ["p1", None], "cd_acordao": [CD_ACORDAO, None], "cd_foro": [CD_FORO, CD_FORO]}
    ).to_csv(arquivo, index=False)
    return pd.read_csv(arquivo)


@responses.activate
def test_baixar_acordaos_le_a_tabela_de_csv_com_celula_vazia(tjms, tmp_path):
    """A coluna de códigos com célula vazia volta de CSV como ``float``: o código sai sem ``.0``; a vazia, recusada."""
    _registrar()
    cjsg = _cjsg_de_csv(tmp_path)
    assert cjsg["cd_acordao"].dtype == "float64"

    with pytest.warns(UserWarning, match=r"Falhas: \(sem processo nem cd_acordao\): entrada_invalida"):
        resultado = tjms.baixar_acordaos(cjsg)

    assert resultado["caminho_acordao"].tolist() == [str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf"), None]
    assert resultado["motivo_falha"].tolist() == [None, "entrada_invalida"]


@responses.activate
def test_baixar_acordao_aceita_o_float_inteiro_do_numpy(tjms, tmp_path):
    """A célula de uma coluna ``float32`` (de parquet, por exemplo) é ``np.float32``, que não é ``float``."""
    _registrar()

    caminho = tjms.baixar_acordao(np.float32(CD_ACORDAO), CD_FORO)

    assert caminho == str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf")


@responses.activate
def test_acordao_ja_baixado_volta_sem_pedido(tjms, tmp_path):
    destino = tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF_FALSO)

    assert tjms.baixar_acordao(CD_ACORDAO, CD_FORO) == str(destino)
    assert not responses.calls


@pytest.mark.parametrize("quebrado", [b"", b"<html>erro</html>"], ids=["vazio", "html"])
@responses.activate
def test_acordao_vazio_ou_html_no_destino_e_baixado_de_novo(tjms, tmp_path, quebrado):
    _registrar()
    destino = tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(quebrado)

    tjms.baixar_acordao(CD_ACORDAO, CD_FORO)

    assert len(responses.calls) == 1
    assert destino.read_bytes() == PDF_FALSO


@responses.activate
def test_baixar_acordaos_aceita_diretorio_path_com_retomada(tjms, tmp_path):
    _registrar()

    resultado = tjms.baixar_acordaos(_cjsg().head(1), tmp_path / "destino", retomada=tmp_path / "pasta")

    assert resultado["caminho_acordao"].tolist() == [str(tmp_path / "destino" / "acordaos" / f"{CD_ACORDAO}.pdf")]
