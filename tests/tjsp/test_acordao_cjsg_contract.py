"""Contratos de ``TJSPScraper.baixar_acordaos``, pelo ``cd_acordao`` do cjsg (#714).

O código é o de :mod:`juscraper.courts._esaj.acordao_cjsg`, que o TJMS e o TJCE
também usam; validação dos códigos, erros de rede e colunas exigidas estão em
``tests/tjce/test_acordao_contract.py``. Aqui ficam a URL do TJSP, as linhas
reais do cjsg dele e a recusa da página de desvio ao login do CAS
(``samples/acordao/getarquivo_sem_caschecked.html``, cuja premissa está em
``tests/_esaj/test_capture_getarquivo_nao_pdf.py``). O corpo do PDF é
:data:`PDF_FALSO`, porque o método só confere o prefixo ``%PDF``.

A rota pela movimentação do processo, ``baixar_acordaos_por_processo``, está em
``test_acordao_contract.py``.
"""

import logging
from pathlib import Path

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.download import MARCA_DO_CAS, PAGINAS_NO_LUGAR_DO_PDF
from juscraper.courts._esaj.parse import cjsg_parse_single_page
from juscraper.courts._esaj.pasta import DocumentoNaoPdfError
from tests._baixar_um import baixar_um
from tests._helpers import PDF_FALSO, caminho_do_sample, load_sample_bytes, params_enviados

GET_ARQUIVO = "https://esaj.tjsp.jus.br/cjsg/getArquivo.do"
CD_ACORDAO, CD_FORO = "20401626", "0"
SEM_CASCHECKED = ("tjsp", "acordao/getarquivo_sem_caschecked.html")
DIAGNOSTICO_CAS = PAGINAS_NO_LUGAR_DO_PDF[MARCA_DO_CAS]


def _cjsg():
    """As duas primeiras linhas como ``cjsg()`` as devolve: o embrulho público troca o ausente por ``None``."""
    caminho = caminho_do_sample("tjsp", "cjsg/single_page.html")
    return _texto_ausente_como_none(cjsg_parse_single_page(str(caminho))).head(2)


def _registrar(cd_acordao=CD_ACORDAO, body=PDF_FALSO, content_type="application/pdf;charset=UTF-8"):
    responses.add(
        responses.GET,
        GET_ARQUIVO,
        body=body,
        content_type=content_type,
        match=[query_param_matcher({"cdAcordao": cd_acordao, "cdForo": CD_FORO, "casChecked": "true"})],
    )


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path))


@responses.activate
def test_o_mesmo_codigo_em_dois_foros_sao_dois_arquivos(tjsp):
    """No TJSP, o tribunal e o Colégio Recursal numeram à parte."""
    for foro in ("0", "9061"):
        responses.add(
            responses.GET, GET_ARQUIVO, body=PDF_FALSO + foro.encode(), content_type="application/pdf",
            match=[query_param_matcher({"cdAcordao": "1947306", "cdForo": foro, "casChecked": "true"})],
        )
    cjsg = pd.DataFrame({"processo": ["a", "b"], "cd_acordao": ["1947306"] * 2, "cd_foro": ["0", "9061"]})
    caminhos = [Path(caminho) for caminho in tjsp.baixar_acordaos(cjsg)["caminho_acordao"]]
    assert [caminho.name for caminho in caminhos] == ["1947306.pdf", "1947306_9061.pdf"]
    assert caminhos[1].read_bytes().endswith(b"9061")


@responses.activate
def test_por_processo_recusa_a_decisao_de_turma_recursal_sem_pedido(tjsp):
    cjsg = pd.DataFrame({
        "processo": ["1000149-71.2024.8.26.0346"], "data_julgamento": ["12/03/2025"], "instancia": ["turma_recursal"],
    })
    with pytest.warns(UserWarning, match="entrada_invalida"):
        baixados = tjsp.baixar_acordaos_por_processo(cjsg)
    assert baixados["motivo_falha"].tolist() == ["entrada_invalida"]
    assert not responses.calls


def test_cjsg_traz_cd_acordao_e_cd_foro():
    linha = _cjsg().iloc[0]

    assert (linha.cd_acordao, linha.cd_foro) == (CD_ACORDAO, CD_FORO)


@responses.activate
def test_baixar_acordao_manda_caschecked_e_grava_o_pdf(tjsp, tmp_path):
    _registrar()

    caminho = baixar_um(tjsp.baixar_acordaos, cd_acordao=CD_ACORDAO, cd_foro=CD_FORO)

    assert caminho == str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    (chamada,) = responses.calls
    assert params_enviados(chamada.request) == {"cdAcordao": CD_ACORDAO, "cdForo": CD_FORO, "casChecked": "true"}


@responses.activate
def test_baixar_acordao_recusa_a_pagina_do_cas(tjsp, tmp_path):
    _registrar(body=load_sample_bytes(*SEM_CASCHECKED), content_type="text/html;charset=UTF-8")

    with pytest.raises(DocumentoNaoPdfError, match="nada foi gravado") as erro:
        baixar_um(tjsp.baixar_acordaos, cd_acordao=CD_ACORDAO, cd_foro=CD_FORO)

    assert erro.value.motivo == "nao_pdf"
    assert DIAGNOSTICO_CAS in str(erro.value)
    assert "Nodo" not in str(erro.value)
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_baixar_acordaos_le_cd_acordao_e_cd_foro_de_cada_linha(tjsp, tmp_path, caplog):
    cjsg = _cjsg()
    _registrar()
    segundo = cjsg.iloc[1]
    _registrar(segundo.cd_acordao, body=load_sample_bytes(*SEM_CASCHECKED), content_type="text/html;charset=UTF-8")

    caplog.set_level(logging.INFO)
    with pytest.warns(UserWarning, match=f"{segundo.processo}: nao_pdf"):
        resultado = tjsp.baixar_acordaos(cjsg)

    assert DIAGNOSTICO_CAS in caplog.text  # o aviso traz só o motivo; o log, a mensagem

    assert resultado["caminho_acordao"].tolist() == [str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf"), None]
    assert resultado["motivo_falha"].tolist() == [None, "nao_pdf"]
    pd.testing.assert_frame_equal(resultado[cjsg.columns], cjsg)
