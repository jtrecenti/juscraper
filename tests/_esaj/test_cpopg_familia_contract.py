"""Contratos offline do ``cpopg`` nos tribunais eSAJ que o ganharam do TJSP (TJAC, TJAL, TJAM, TJCE e TJMS).

Os samples são de ``tests/fixtures/capture/_esaj_cpopg.py``: a busca pelo
CNJ cai direto na página do processo, que já traz todas as movimentações
(``tabelaTodasMovimentacoes``), e cada documento público passa por
``abrirDocumentoVinculadoMovimentacao.do``, que redireciona (302) para a pasta
digital gravada em ``samples/documentos/``, e por ``getPDF.do`` com os
``parametros`` daquela pasta. O fluxo do TJSP, com as movimentações por AJAX,
está em ``tests/tjsp/``. No TJMS, a busca fica em ``cpopg5/`` e leva o token
do reCAPTCHA e o ``uuidCaptcha`` da sessão; o Chrome que gera os tokens sai
trocado por um gerador falso (``trocar_o_recaptcha``), e os casos que só o
reCAPTCHA tem estão em ``tests/tjms/test_cpopg_contract.py``.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.courts._esaj.cpopg_parse import cpopg_parse_single
from tests._esaj._cpopg_familia_contract import (
    CNJS,
    ROTA_DOCUMENTO,
    publicos,
    registrar_busca,
    registrar_documento,
    rotas_da_busca,
    trocar_o_recaptcha,
)
from tests._helpers import PDF_FALSO, caminho_do_sample, chamadas_para, params_enviados, rotas_enviadas
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio

TRIBUNAIS = pytest.mark.parametrize("sigla", sorted(CNJS))


@pytest.fixture(autouse=True)
def _recaptcha_falso(mocker):
    trocar_o_recaptcha(mocker)


@TRIBUNAIS
@responses.activate
def test_cpopg_le_o_processo_com_todas_as_movimentacoes_da_pagina(sigla, tmp_path, mocker):
    """A página já traz a lista inteira: nenhum pedido ao ``carregarMovimentacoesAjax.do`` do TJSP."""
    mocker.patch("time.sleep")
    cnj = CNJS[sigla]
    registrar_busca(sigla, cnj)

    tabelas = jus.scraper(sigla, download_path=str(tmp_path)).cpopg(cnj)

    esperado = cpopg_parse_single(str(caminho_do_sample(sigla, "cpopg/search.html")))
    basicos = tabelas["basicos"]
    assert basicos["processo"].tolist() == [cnj]
    codigo = basicos["cd_processo"].iloc[0]
    assert f"processo.codigo={codigo}" in caminho_do_sample(sigla, "cpopg/search.html").read_text(encoding="utf-8")
    for nome, tabela in tabelas.items():
        assert list(tabela.columns[:3]) == ["file_path", "id_cnj", "cd_processo"], nome
        assert set(tabela["id_cnj"]) <= {cnj}, nome
        assert set(tabela["cd_processo"]) <= {codigo}, nome
    assert basicos["motivo_falha"].tolist() == [None]
    assert basicos["classe"].tolist() == ["Procedimento Comum Cível"]
    assert len(tabelas["movimentacoes"]) == len(esperado["movimentacoes"]) > 20
    assert len(tabelas["partes"]) >= 2
    assert tabelas["movimentacoes"]["caminho_documento"].isna().all()
    assert rotas_enviadas() == rotas_da_busca(sigla)


@TRIBUNAIS
@responses.activate
def test_download_pecas_baixa_os_documentos_publicos(sigla, tmp_path, mocker):
    """Cada documento público sai pela pasta, na sessão que abriu o processo, e vai para ``diretorio``."""
    mocker.patch("time.sleep")
    cnj = CNJS[sigla]
    registrar_busca(sigla, cnj)
    documentos = publicos(sigla)
    for cd_documento in documentos:
        registrar_documento(sigla, cd_documento)
    diretorio = tmp_path / "pecas"

    tabelas = jus.scraper(sigla, download_path=str(tmp_path / "download")).cpopg(
        cnj, download_pecas=True, diretorio=diretorio,
    )

    assert [params_enviados(r)["cdDocumento"] for r in chamadas_para(ROTA_DOCUMENTO)] == documentos
    assert rotas_enviadas()[: len(rotas_da_busca(sigla))] == rotas_da_busca(sigla)
    assert len(chamadas_para("getPDF.do")) == len(documentos)
    movimentacoes = tabelas["movimentacoes"].drop_duplicates("cd_documento").set_index("cd_documento")
    for cd_documento in documentos:
        caminho = Path(movimentacoes.loc[cd_documento, "caminho_documento"])
        assert caminho.parts[-4:] == ("cpopg", "".join(filter(str.isdigit, cnj)), "documentos", f"{cd_documento}.pdf")
        assert caminho.is_relative_to(diretorio)
        assert caminho.read_bytes() == PDF_FALSO


@TRIBUNAIS
@responses.activate
def test_numero_sem_processo_sai_nao_encontrado(sigla, tmp_path, mocker):
    mocker.patch("time.sleep")
    cnj = cnj_ficticio(9999999, 2024, CNJS[sigla][18:20], "0001")
    registrar_busca(sigla, cnj, "cpopg/search_sem_informacoes.html")

    with pytest.warns(UserWarning, match=rf"{sigla.upper()}Scraper\.cpopg: .*{cnj}: nao_encontrado"):
        tabelas = jus.scraper(sigla, download_path=str(tmp_path)).cpopg(cnj)

    assert tabelas["basicos"][["processo", "motivo_falha"]].values.tolist() == [[cnj, "nao_encontrado"]]
    assert tabelas["movimentacoes"].empty
