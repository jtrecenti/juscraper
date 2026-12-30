"""Contratos de ``baixar_acordaos_por_processo`` no TJAL, pela movimentação do processo.

A consulta de 2º grau do TJAL está em ``cposg5/``: ``cposg/open.do`` serve a
casca Next.js do "Portal de Serviços" (sonda de 11/12/2026), e a rota direta
do ``cd_acordao`` do cjsg (``cjsg/getArquivo.do``) pede reCAPTCHA (#467).

Desde dezembro de 2026, a página do processo no ``cposg5/`` traz só o
``#containerMovimentacoesAjax`` vazio, e as movimentações vêm de
``carregarMovimentacoesAjax.do``, como no TJSP (sonda de 23/12/2026; até
11/12/2026, vinham na própria página).

Samples de ``tests/fixtures/capture/tjal.py``, todos da 1ª Câmara Cível:

- ``apelacao``: 0724125-83.2025.8.02.0001, julgado em 23/09/2026. O documento
  22 pede a senha do processo; o 23 é o acórdão.
- ``embargos``: 0741201-23.2025.8.02.0001, julgado em 23/09/2026. A busca abre
  o modal de incidentes (principal ``P0000BOEZ0000`` e embargos
  ``P0000BOEZ12KW``); no incidente, o 23 pede a senha e o 24 é o acórdão dos
  embargos, tipado como "Acórdão".
- ``com_senha``: 0001339-08.2008.8.02.0058, a partir de 24/09/2026. A busca
  lista dois processos; os dois documentos depois da data (57 e 59) pedem a
  senha.
- ``sem_informacoes``: número fora da consulta pública.
"""

import logging
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._esaj.acordao import (
    AcordaoNaoEncontradoError,
    ProcessoNaoEncontradoError,
    RespostaInesperadaError,
)
from juscraper.courts._esaj.pasta import parse_parametros_pasta
from tests._baixar_um import baixar_um
from tests._helpers import (
    PDF_FALSO,
    chamadas_para,
    load_sample,
    params_enviados,
    registrar_rota_acordao,
    registrar_rotas_acordao_por_numero,
    trocar,
    url_enviada,
)
from tests.tjal._acordao_contract import APELACAO, JULGAMENTO

BASE = "https://www2.tjal.jus.br/"
CPOSG = "cposg5/"
EMBARGOS = "0741201-23.2025.8.02.0001"
COM_SENHA = "0001339-08.2008.8.02.0058"
SEM_INFORMACOES = "0700000-00.2026.8.02.0001"


@pytest.fixture
def tjal(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjal", download_path=str(tmp_path))


@responses.activate
def test_baixa_acordao_da_apelacao_pelo_cposg5(tjal, tmp_path):
    registrar_rota_acordao("tjal", "apelacao", BASE, CPOSG)

    caminho = baixar_um(tjal.baixar_acordaos_por_processo, processo=APELACAO, data_julgamento=JULGAMENTO)

    assert caminho == str(tmp_path / "acordaos" / "07241258320258020001_P0000C1QZ0000_23.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    busca = params_enviados(chamadas_para("search.do")[0])
    assert busca["dePesquisaNuUnificado"] == APELACAO
    assert busca["numeroDigitoAnoUnificado"] == "0724125-83.2025"
    assert busca["foroNumeroUnificado"] == "0001"
    # A consulta vai ao cposg5/: o cposg/ antigo virou o portal Next.js.
    assert url_enviada(chamadas_para("search.do")[0]).startswith(f"{BASE}{CPOSG}search.do?")
    parametros = parse_parametros_pasta(load_sample("tjal", "acordao/apelacao/pasta_P0000C1QZ0000_23.html"))
    assert url_enviada(chamadas_para("getPDF.do")[0]) == f"{BASE}pastadigital/getPDF.do?{parametros}"
    # A página do processo não traz as movimentações: vêm do AJAX, do processo aberto pela busca.
    ajax = chamadas_para("carregarMovimentacoesAjax.do")
    assert ajax
    assert {params_enviados(r)["cdProcesso"] for r in ajax} == {"P0000C1QZ0000"}


@responses.activate
def test_pagina_sem_movimentacoes_nem_container_ajax_levanta_resposta_inesperada(tjal):
    """Sem as duas marcas, ler a página daria processo sem documento e ``sem_acordao``."""
    html = trocar(load_sample("tjal", "acordao/apelacao/search.html"), 'id="containerMovimentacoesAjax"', "")
    responses.add(responses.GET, f"{BASE}{CPOSG}search.do", body=html, content_type="text/html;charset=UTF-8")
    registrar_rota_acordao("tjal", "apelacao", BASE, CPOSG)

    with pytest.raises(RespostaInesperadaError, match="sem a tabela de movimentações") as erro:
        baixar_um(tjal.baixar_acordaos_por_processo, processo=APELACAO, data_julgamento=JULGAMENTO)

    assert erro.value.motivo == "resposta_inesperada"
    assert not chamadas_para("carregarMovimentacoesAjax.do")


@responses.activate
def test_pula_documento_com_senha_antes_do_acordao_e_avisa(tjal, caplog):
    registrar_rota_acordao("tjal", "apelacao", BASE, CPOSG)

    with caplog.at_level(logging.WARNING, logger="juscraper._esaj.acordao"):
        baixar_um(tjal.baixar_acordaos_por_processo, processo=APELACAO, data_julgamento=JULGAMENTO)

    verificados = [params_enviados(r)["cdDocumento"] for r in chamadas_para("verificarAcessoMovimentacao.do")]
    assert verificados == ["22", "23"]
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(avisos) == 1
    assert "1 documento(s) com senha pulado(s) antes do documento 23" in avisos[0]
    assert f"pode não ser o da data {JULGAMENTO}" in avisos[0]


@responses.activate
def test_embargos_baixa_o_acordao_do_incidente(tjal):
    registrar_rota_acordao("tjal", "embargos", BASE, CPOSG)

    caminho = baixar_um(tjal.baixar_acordaos_por_processo, processo=EMBARGOS, data_julgamento=JULGAMENTO)

    assert caminho.endswith("07412012320258020001_P0000BOEZ12KW_24.pdf")
    abertos = sorted(params_enviados(r)["processo.codigo"] for r in chamadas_para("show.do"))
    assert abertos == ["P0000BOEZ0000", "P0000BOEZ12KW"]


@responses.activate
def test_acordao_atras_da_senha_explica_e_nao_grava(tjal, tmp_path):
    registrar_rota_acordao("tjal", "com_senha", BASE, CPOSG)

    with pytest.raises(AcordaoNaoEncontradoError, match=r"24/09/2026.*2 pede\(m\) a senha do processo") as erro:
        baixar_um(tjal.baixar_acordaos_por_processo, processo=COM_SENHA, data_julgamento="24/09/2026")

    assert erro.value.motivo == "sem_acordao"
    assert not (tmp_path / "acordaos").exists()
    assert not chamadas_para("getPDF.do")


@responses.activate
def test_processo_fora_da_consulta_publica(tjal):
    registrar_rota_acordao("tjal", "sem_informacoes", BASE, CPOSG)

    with pytest.raises(ProcessoNaoEncontradoError, match="segredo de justiça") as erro:
        baixar_um(tjal.baixar_acordaos_por_processo, processo=SEM_INFORMACOES, data_julgamento="01/01/2026")

    assert erro.value.motivo == "nao_encontrado"


@responses.activate
def test_baixar_acordaos_por_processo_devolve_caminho_e_motivo_por_linha(tjal):
    registrar_rotas_acordao_por_numero(
        "tjal", BASE, CPOSG,
        {APELACAO: "apelacao", COM_SENHA: "com_senha", SEM_INFORMACOES: "sem_informacoes"},
    )
    cjsg = pd.DataFrame(
        {
            "processo": [APELACAO, SEM_INFORMACOES, COM_SENHA],
            "data_julgamento": [JULGAMENTO, "01/01/2026", "24/09/2026"],
            "cd_acordao": ["879602", "1", "2"],
        }
    )

    with pytest.warns(UserWarning, match=r"2 download\(s\) de acórdão falharam"):
        saida = tjal.baixar_acordaos_por_processo(cjsg)

    assert list(saida.columns) == ["processo", "data_julgamento", "cd_acordao", "caminho_acordao", "motivo_falha"]
    assert saida["caminho_acordao"].isna().tolist() == [False, True, True]
    assert saida["caminho_acordao"].iloc[0].endswith("_P0000C1QZ0000_23.pdf")
    assert saida["motivo_falha"].tolist() == [None, "nao_encontrado", "sem_acordao"]


def test_tjal_nao_oferece_a_rota_direta_do_cd_acordao(tjal):
    """``cjsg/getArquivo.do`` pede reCAPTCHA no TJAL: só a rota pela movimentação."""
    assert not hasattr(tjal, "baixar_acordaos")
