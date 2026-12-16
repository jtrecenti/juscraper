"""Contrato da retomada no ``cposg`` do TJSP: cada processo vai para a pasta com as linhas dele.

Como no ``cpopg`` (``test_cpopg_retomada_contract.py``): com ``retomada``, o
laço em disco passa ao laço de itens comum, cada processo é baixado numa pasta
temporária e lido nas linhas do ``cposg``, que vão para a pasta da retomada, e
o motivo da falha fica no índice dela.
"""
from __future__ import annotations

import contextlib
import sqlite3

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.utils.pagination import _tabelas
from tests._helpers import chamadas_para, params_enviados
from tests.tjsp._pasta_do_composto import pastas_da_chamada
from tests.tjsp.test_cposg_contract import (
    CNJ,
    CNJ_SEM_INFORMACOES,
    CPOSG_COLUNAS_ORDENADAS,
    ESAJ,
    _registrar_busca,
    _registrar_busca_sem_informacoes,
    _registrar_movimentacoes,
)

INVALIDO = "123"
IDS = [CNJ_SEM_INFORMACOES, INVALIDO, CNJ]
MOTIVOS = ["nao_encontrado", "entrada_invalida", None]


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    # A página inicial vem antes de cada busca, também da que falha.
    responses.add(responses.GET, f"{ESAJ}/cposg/open.do", body="", status=200)
    if falha is not None:

        def levantar(_pedido: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
            raise falha

        responses.add_callback(
            responses.GET, f"{ESAJ}/cposg/search.do", callback=levantar,
            match=[query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
        )
    elif cnj == CNJ_SEM_INFORMACOES:
        _registrar_busca_sem_informacoes()
    else:
        _registrar_busca()
        _registrar_movimentacoes()


def _consultados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    return [str(params_enviados(pedido)["dePesquisaNuUnificado"]) for pedido in chamadas_para("search.do")]


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tjsp, tmp_path):
    """A interrupção no 3º processo deixa os dois primeiros na pasta; ``nao_encontrado`` não é pedido de novo."""
    _registrar(CNJ_SEM_INFORMACOES)
    _registrar(CNJ, KeyboardInterrupt())
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        tjsp.cposg(IDS, retomada=pasta)
    assert tjsp.cposg_parse(pasta)["motivo_falha"].tolist() == MOTIVOS[:2]

    responses.reset()
    _registrar(CNJ)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        retomado = tjsp.cposg(IDS, retomada=pasta)
    assert _consultados() == [CNJ]
    assert retomado["motivo_falha"].tolist() == MOTIVOS
    assert list(retomado.columns) == CPOSG_COLUNAS_ORDENADAS
    assert pastas_da_chamada(tmp_path / "download", "cposg") == []

    _registrar(CNJ_SEM_INFORMACOES)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        sem_pasta = tjsp.cposg(IDS)
    ordem = {numero: posicao for posicao, numero in enumerate([CNJ_SEM_INFORMACOES, INVALIDO, CNJ])}
    sem_pasta = sem_pasta.sort_values("processo", key=lambda coluna: coluna.map(ordem), ignore_index=True)
    pd.testing.assert_frame_equal(retomado, sem_pasta, check_dtype=False)


@responses.activate
def test_falha_passageira_e_pedida_de_novo_e_o_motivo_fica_no_banco(tjsp, tmp_path):
    _registrar(CNJ_SEM_INFORMACOES)
    _registrar(CNJ, requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"{CNJ}: conexao"):
        primeira = tjsp.cposg([CNJ_SEM_INFORMACOES, CNJ], retomada=pasta)
    assert primeira["motivo_falha"].tolist() == ["nao_encontrado", "conexao"]
    with contextlib.closing(sqlite3.connect(pasta / "retomada.sqlite")) as con:
        sql = "SELECT motivo FROM unidades WHERE ordem_tabela = 0 ORDER BY numero"
        motivos = [linha[0] for linha in con.execute(sql)]
    assert motivos == ["nao_encontrado", "conexao"]
    assert not list(pasta.rglob("falhas_download.json"))

    responses.reset()
    _registrar(CNJ)
    with pytest.warns(UserWarning, match="nao_encontrado") as avisos:
        segunda = tjsp.cposg([CNJ_SEM_INFORMACOES, CNJ], retomada=pasta)
    assert _consultados() == [CNJ]
    assert "conexao" not in str(avisos[0].message)
    assert segunda["motivo_falha"].tolist() == ["nao_encontrado", None]
    assert segunda["classe"].tolist() == [None, "Apelação Cível"]


@responses.activate
def test_outra_lista_e_recusada_antes_de_pedir(tjsp, tmp_path):
    _registrar(CNJ_SEM_INFORMACOES)
    _registrar(CNJ)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="nao_encontrado"):
        tjsp.cposg(IDS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="id_cnj"):
        tjsp.cposg(IDS[::-1], retomada=pasta)
    assert not responses.calls


@responses.activate
def test_download_devolve_a_pasta_que_o_parse_le_e_o_composto_nao_pede_de_novo(tjsp, tmp_path):
    _registrar(CNJ_SEM_INFORMACOES)
    _registrar(CNJ)
    with pytest.warns(UserWarning, match=r"TJSPScraper\.cposg_download: .*nao_encontrado"):
        pasta = tjsp.cposg_download(IDS, retomada=tmp_path / "retomada")
    assert pasta == str(tmp_path / "retomada")
    lida = tjsp.cposg_parse(pasta)
    responses.reset()

    with pytest.warns(UserWarning, match=r"TJSPScraper\.cposg: .*nao_encontrado"):
        pd.testing.assert_frame_equal(tjsp.cposg(IDS, retomada=pasta), lida)
    assert not responses.calls
    assert lida["motivo_falha"].tolist() == MOTIVOS
    assert len(lida["movimentacoes"][2]) == 24


@responses.activate
def test_erro_do_raspador_vira_linha_e_a_retomada_pede_o_processo_de_novo(tjsp, tmp_path):
    """O erro do raspador vira linha ``resposta_inesperada`` (antes, ``ColetaParcialError``); a retomada o repete."""
    _registrar(CNJ_SEM_INFORMACOES)
    _registrar(CNJ, AttributeError("quebrou"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        primeira = tjsp.cposg(IDS, retomada=pasta)
    assert primeira["motivo_falha"].tolist() == [*MOTIVOS[:2], "resposta_inesperada"]
    assert list(primeira.columns) == CPOSG_COLUNAS_ORDENADAS

    responses.reset()
    _registrar(CNJ)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        segunda = tjsp.cposg(IDS, retomada=pasta)
    assert _consultados() == [CNJ]
    assert segunda["motivo_falha"].tolist() == MOTIVOS


def test_pasta_de_outro_metodo_e_recusada_pelo_parse_sem_apagar(tjsp, tmp_path):
    """O ``cpopg_parse`` não lê a pasta do ``cposg``, nem o ``cposg_parse`` a do ``cpopg``: ``PastaRecusadaError``.

    Sem a conferência, a pasta do ``cposg`` voltava do ``cpopg_parse`` com as tabelas vazias.
    """
    with pytest.warns(UserWarning, match="entrada_invalida"):
        do_cpopg = tjsp.cpopg_download([INVALIDO], retomada=tmp_path / "cpopg")
    with pytest.warns(UserWarning, match="entrada_invalida"):
        do_cposg = tjsp.cposg_download([INVALIDO], retomada=tmp_path / "cposg")
    antes = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    with pytest.raises(PastaRecusadaError, match=r"TJSP\.cposg, e esta leitura é a de TJSP\.cpopg"):
        tjsp.cpopg_parse(do_cposg)
    with pytest.raises(PastaRecusadaError, match=r"TJSP\.cpopg, e esta leitura é a de TJSP\.cposg"):
        tjsp.cposg_parse(do_cpopg)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == antes


@responses.activate
def test_download_avisa_pelo_indice_sem_ler_a_tabela(tjsp, tmp_path, mocker):
    """O aviso do ``cposg_download`` com ``retomada`` sai do índice: nenhuma tabela da pasta é lida."""
    _registrar(CNJ_SEM_INFORMACOES)
    juntar = mocker.spy(_tabelas, "juntar")
    with pytest.warns(UserWarning, match=f"{CNJ_SEM_INFORMACOES}: nao_encontrado.*{INVALIDO}: entrada_invalida"):
        pasta = tjsp.cposg_download([CNJ_SEM_INFORMACOES, INVALIDO], retomada=tmp_path / "retomada")
    assert juntar.call_count == 0
    assert tjsp.cposg_parse(pasta)["motivo_falha"].tolist() == ["nao_encontrado", "entrada_invalida"]
