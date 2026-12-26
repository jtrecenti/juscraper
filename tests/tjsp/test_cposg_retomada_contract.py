"""Contrato da retomada no ``cposg`` do TJSP: cada processo vai para a pasta com as linhas dele.

Como no ``cpopg`` (``test_cpopg_retomada_contract.py``): com ``retomada``, o
laço em disco passa ao laço de itens comum, cada processo é baixado numa pasta
temporária e lido nas linhas do ``cposg``, que vão para a pasta da retomada, e
o motivo da falha fica no índice dela.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts._esaj.falhas_processo import com_linhas_de_falha
from juscraper.courts.tjsp import client as cliente_tjsp
from juscraper.utils.pagination import _tabelas
from tests.tjsp._cposg_contract import CNJ, CNJ_SEM_INFORMACOES, CPOSG_COLUNAS_ORDENADAS
from tests.tjsp._cposg_retomada_contract import INVALIDO, _registrar


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)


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


@responses.activate
def test_consulta_refeita_mantem_o_processo_lido_em_parte(tjsp, tmp_path, mocker):
    """O processo gravado com as linhas e um arquivo recusado, refeito sem conexão, mantém as linhas gravadas.

    O arquivo recusado (o recurso que o parse não lê) deixa ``resposta_inesperada``, motivo passageiro, no índice, e
    a retomada pede o processo de novo. Antes, a consulta refeita que falhava trocava as linhas pela linha de falha.
    """
    _registrar(CNJ)
    ler = cliente_tjsp.linhas_do_processo

    def com_um_arquivo_recusado(arquivos: list[Path], sem_arquivo: dict[str, str]) -> pd.DataFrame:
        linhas = ler(arquivos, sem_arquivo)
        recusado = {"processo": CNJ, "motivo_falha": "resposta_inesperada"}
        return com_linhas_de_falha(linhas, [recusado]) if arquivos else linhas

    mocker.patch.object(cliente_tjsp, "linhas_do_processo", com_um_arquivo_recusado)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        primeira = tjsp.cposg([CNJ], retomada=pasta)
    assert primeira["classe"].notna().any()
    responses.reset()

    with (
        pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"),
        pytest.warns(UserWarning, match=f"consulta refeita voltou sem os dados de 1 item.*{CNJ}: conexao"),
    ):
        mantida = tjsp.cposg([CNJ], retomada=pasta)

    assert len(responses.calls) > 0
    pd.testing.assert_frame_equal(mantida, primeira)


@responses.activate
def test_pasta_gravada_antes_de_cd_processo_traz_a_coluna_vazia(tjsp, tmp_path, mocker):
    """A pasta guarda as linhas já lidas, sem o código do processo: a coluna sai, vazia, e as outras ficam."""
    _registrar(CNJ)
    ler = cliente_tjsp.linhas_do_processo
    mocker.patch.object(cliente_tjsp, "linhas_do_processo", lambda *args: ler(*args).drop(columns="cd_processo"))

    df = tjsp.cposg([CNJ], retomada=tmp_path / "retomada")

    assert list(df.columns) == CPOSG_COLUNAS_ORDENADAS
    assert df["cd_processo"].isna().all()
    assert df["id_cnj"].tolist() == [CNJ]
