"""Contratos de ``TJSPScraper.baixar_acordao`` e ``baixar_acordaos``, pelo ``cd_acordao`` do cjsg (#714).

O código é o de :mod:`juscraper.courts._esaj.acordao_cjsg`, que o TJMS e o TJCE
também usam; validação dos códigos, erros de rede e colunas exigidas estão em
``tests/tjce/test_acordao_contract.py``. Aqui fica o que é do TJSP: o
``casChecked=true`` que pula o desvio ao login do CAS, e a página que o
``getArquivo.do`` devolve sem ele (``samples/acordao/getarquivo_sem_caschecked.html``,
de ``tests/fixtures/capture/tjsp.py``). O corpo do PDF é :data:`PDF_FALSO`,
porque o método só confere o prefixo ``%PDF``.

A rota pela movimentação do processo, ``baixar_acordao_por_processo``, está em
``test_acordao_contract.py``.
"""

from pathlib import Path

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.base import _texto_ausente_como_none
from juscraper.courts._esaj.parse import _parse_single_page
from juscraper.courts._esaj.pasta import DocumentoNaoPdfError
from tests._helpers import PDF_FALSO, load_sample_bytes, params_enviados

GET_ARQUIVO = "https://esaj.tjsp.jus.br/cjsg/getArquivo.do"
CD_ACORDAO, CD_FORO = "20401626", "0"
SEM_CASCHECKED = ("tjsp", "acordao/getarquivo_sem_caschecked.html")


def _cjsg():
    """As duas primeiras linhas como ``cjsg()`` as devolve: o embrulho público troca o ausente por ``None``."""
    caminho = Path(__file__).parent / "samples/cjsg/single_page.html"
    return _texto_ausente_como_none(_parse_single_page(str(caminho))).head(2)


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


def test_cjsg_traz_cd_acordao_e_cd_foro():
    linha = _cjsg().iloc[0]

    assert (linha.cd_acordao, linha.cd_foro) == (CD_ACORDAO, CD_FORO)


def test_sem_caschecked_o_portal_redireciona_para_a_url_com_ele():
    """O sample prova a premissa: sem login no CAS, a página manda para a URL com ``casChecked=true``."""
    pagina = load_sample_bytes(*SEM_CASCHECKED).decode()

    assert not pagina.lstrip().startswith("%PDF")
    assert f"/cjsg/getArquivo.do?cdAcordao={CD_ACORDAO}&cdForo={CD_FORO}&casChecked=true" in pagina


@responses.activate
def test_baixar_acordao_manda_caschecked_e_grava_o_pdf(tjsp, tmp_path):
    _registrar()

    caminho = tjsp.baixar_acordao(CD_ACORDAO, CD_FORO)

    assert caminho == str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    (chamada,) = responses.calls
    assert params_enviados(chamada.request) == {"cdAcordao": CD_ACORDAO, "cdForo": CD_FORO, "casChecked": "true"}


@responses.activate
def test_baixar_acordao_recusa_a_pagina_do_cas(tjsp, tmp_path):
    _registrar(body=load_sample_bytes(*SEM_CASCHECKED), content_type="text/html;charset=UTF-8")

    with pytest.raises(DocumentoNaoPdfError, match="nada foi gravado") as erro:
        tjsp.baixar_acordao(CD_ACORDAO, CD_FORO)

    assert erro.value.motivo == "nao_pdf"
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_baixar_acordaos_le_cd_acordao_e_cd_foro_de_cada_linha(tjsp, tmp_path):
    cjsg = _cjsg()
    _registrar()
    segundo = cjsg.iloc[1]
    _registrar(segundo.cd_acordao, body=load_sample_bytes(*SEM_CASCHECKED), content_type="text/html;charset=UTF-8")

    with pytest.warns(UserWarning, match=f"{segundo.processo}: nao_pdf"):
        resultado = tjsp.baixar_acordaos(cjsg)

    assert resultado["caminho_acordao"].tolist() == [str(tmp_path / "acordaos" / f"{CD_ACORDAO}.pdf"), None]
    assert resultado["motivo_falha"].tolist() == [None, "nao_pdf"]
    pd.testing.assert_frame_equal(resultado[cjsg.columns], cjsg)


@pytest.mark.integration
def test_baixar_acordao_numa_sessao_nova_sem_login(tmp_path):
    """Sessão recém-criada, sem passar pelo cjsg: o ``casChecked`` basta para o PDF vir (#714)."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    caminho = Path(scraper.baixar_acordao(CD_ACORDAO, CD_FORO))

    assert caminho.name == f"{CD_ACORDAO}.pdf"
    assert caminho.read_bytes().startswith(b"%PDF")


@pytest.mark.integration
def test_baixar_acordaos_ao_vivo(tmp_path):
    cjsg = pd.DataFrame({"cd_acordao": [CD_ACORDAO], "cd_foro": [CD_FORO]})

    resultado = jus.scraper("tjsp").baixar_acordaos(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
