"""Contratos de ``baixar_acordaos_por_processo`` no TJAM, pela movimentação do processo.

A consulta de 2º grau do TJAM está em ``cposgcr/``: ``cposg/open.do`` responde
503 e ``cposg5/open.do`` leva ao login do portal (sonda de 15/12/2026). A rota
direta do ``cd_acordao`` do cjsg (``cjsg/getArquivo.do``) pede reCAPTCHA
(#468), com ou sem ``casChecked`` (sondas de 28/11/2026 e 15/12/2026).

Samples de ``tests/fixtures/capture/tjam.py``:

- ``apelacao``: 0696361-10.2021.8.04.0001, julgado em 26/05/2025. O documento
  26 pede a senha do processo; o 28 é o acórdão.
- ``sem_informacoes``: número fora da consulta pública.
- ``modal_incidentes``: 0627605-27.2013.8.04.0001, julgado em 26/05/2025. A
  busca cai no modal de incidentes (a apelação e dois incidentes); o
  acórdão é o documento 74 da apelação.
"""

import logging
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._esaj.acordao import ProcessoNaoEncontradoError
from juscraper.courts._esaj.pasta import parse_parametros_pasta
from tests._baixar_um import baixar_um
from tests._helpers import (
    PDF_FALSO,
    chamadas_para,
    load_sample,
    params_enviados,
    registrar_rota_acordao,
    registrar_rotas_acordao_por_numero,
    url_enviada,
)
from tests.tjam._acordao_contract import APELACAO, JULGAMENTO

BASE = "https://consultasaj.tjam.jus.br/"
CPOSG = "cposgcr/"
SEM_INFORMACOES = "0700000-00.2026.8.04.0001"
COM_MODAL = "0627605-27.2013.8.04.0001"


@pytest.fixture
def tjam(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjam", download_path=str(tmp_path))


@responses.activate
def test_baixa_acordao_da_apelacao_pelo_cposgcr(tjam, tmp_path):
    registrar_rota_acordao("tjam", "apelacao", BASE, CPOSG)

    caminho = baixar_um(tjam.baixar_acordaos_por_processo, processo=APELACAO, data_julgamento=JULGAMENTO)

    assert caminho == str(tmp_path / "acordaos" / "06963611020218040001_P00009HNK0000_28.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    busca = params_enviados(chamadas_para("search.do")[0])
    assert busca["dePesquisaNuUnificado"] == APELACAO
    assert busca["numeroDigitoAnoUnificado"] == "0696361-10.2021"
    assert busca["foroNumeroUnificado"] == "0001"
    # A consulta vai ao cposgcr/: o cposg/ responde 503 e o cposg5/ pede login.
    assert url_enviada(chamadas_para("search.do")[0]).startswith(f"{BASE}{CPOSG}search.do?")
    parametros = parse_parametros_pasta(load_sample("tjam", "acordao/apelacao/pasta_P00009HNK0000_28.html"))
    assert url_enviada(chamadas_para("getPDF.do")[0]) == f"{BASE}pastadigital/getPDF.do?{parametros}"
    # As movimentações vêm na página do processo, sem AJAX.
    assert not chamadas_para("carregarMovimentacoesAjax.do")


@responses.activate
def test_baixa_acordao_pelo_modal_de_incidentes(tjam, tmp_path):
    registrar_rota_acordao("tjam", "modal_incidentes", BASE, CPOSG)

    caminho = baixar_um(tjam.baixar_acordaos_por_processo, processo=COM_MODAL, data_julgamento=JULGAMENTO)

    assert caminho == str(tmp_path / "acordaos" / "06276052720138040001_P00008GJO0000_74.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    # Cada processo do modal vem do próprio show.do.
    abertos = {params_enviados(r)["processo.codigo"] for r in chamadas_para("show.do")}
    assert abertos == {"P00008GJO0000", "P00009K2Y0000", "P0000A5F40000"}
    verificados = [params_enviados(r)["cdDocumento"] for r in chamadas_para("verificarAcessoMovimentacao.do")]
    assert verificados == ["74"]


@responses.activate
def test_pula_documento_com_senha_antes_do_acordao_e_avisa(tjam, caplog):
    registrar_rota_acordao("tjam", "apelacao", BASE, CPOSG)

    with caplog.at_level(logging.WARNING, logger="juscraper._esaj.acordao"):
        baixar_um(tjam.baixar_acordaos_por_processo, processo=APELACAO, data_julgamento=JULGAMENTO)

    verificados = [params_enviados(r)["cdDocumento"] for r in chamadas_para("verificarAcessoMovimentacao.do")]
    assert verificados == ["26", "28"]
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(avisos) == 1
    assert "1 documento(s) com senha pulado(s) antes do documento 28" in avisos[0]
    assert f"pode não ser o da data {JULGAMENTO}" in avisos[0]


@responses.activate
def test_processo_fora_da_consulta_publica(tjam):
    registrar_rota_acordao("tjam", "sem_informacoes", BASE, CPOSG)

    with pytest.raises(ProcessoNaoEncontradoError, match="segredo de justiça") as erro:
        baixar_um(tjam.baixar_acordaos_por_processo, processo=SEM_INFORMACOES, data_julgamento="01/01/2026")

    assert erro.value.motivo == "nao_encontrado"


@responses.activate
def test_baixar_acordaos_por_processo_devolve_caminho_e_motivo_por_linha(tjam):
    registrar_rotas_acordao_por_numero("tjam", BASE, CPOSG, {APELACAO: "apelacao", SEM_INFORMACOES: "sem_informacoes"})
    cjsg = pd.DataFrame(
        {
            "processo": [APELACAO, SEM_INFORMACOES],
            "data_julgamento": [JULGAMENTO, "01/01/2026"],
            "cd_acordao": ["3363939", "1"],
        }
    )

    with pytest.warns(UserWarning, match=r"1 download\(s\) de acórdão falharam"):
        saida = tjam.baixar_acordaos_por_processo(cjsg)

    assert list(saida.columns) == ["processo", "data_julgamento", "cd_acordao", "caminho_acordao", "motivo_falha"]
    assert saida["caminho_acordao"].isna().tolist() == [False, True]
    assert saida["caminho_acordao"].iloc[0].endswith("_P00009HNK0000_28.pdf")
    assert saida["motivo_falha"].tolist() == [None, "nao_encontrado"]


def test_tjam_nao_oferece_a_rota_direta_do_cd_acordao(tjam):
    """``cjsg/getArquivo.do`` pede reCAPTCHA no TJAM: só a rota pela movimentação."""
    assert not hasattr(tjam, "baixar_acordaos")
