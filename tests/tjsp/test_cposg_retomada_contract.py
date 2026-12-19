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
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.utils.pagination import _tabelas
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel, chamadas_para, params_enviados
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

        responses.add_callback(
            responses.GET, f"{ESAJ}/cposg/search.do", callback=levantar(falha),
            match=[query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
        )
    elif cnj == CNJ_SEM_INFORMACOES:
        _registrar_busca_sem_informacoes()
    elif cnj == CNJ:  # o número inválido não é pedido
        _registrar_busca()
        _registrar_movimentacoes()


def _consultados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    return [str(params_enviados(pedido)["dePesquisaNuUnificado"]) for pedido in chamadas_para("search.do")]


def _na_ordem_de_ids(linhas: pd.DataFrame) -> pd.DataFrame:
    """As linhas na ordem de ``IDS``: a coleta sem pasta as devolve em outra."""
    ordem = {numero: posicao for posicao, numero in enumerate(IDS)}
    return linhas.sort_values("processo", key=lambda coluna: coluna.map(ordem), ignore_index=True)


def lote_retomavel(tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cposg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)

    def conferir(lida: pd.DataFrame) -> None:
        assert list(lida.columns) == CPOSG_COLUNAS_ORDENADAS
        assert lida["motivo_falha"].tolist() == MOTIVOS
        assert lida["classe"].tolist() == [None, None, "Apelação Cível"]
        assert len(lida["movimentacoes"][2]) == 24
        assert pastas_da_chamada(tmp_path / "download", "cposg") == []

    return LoteRetomavel(
        IDS, _registrar, _consultados,
        consultar=lambda ids, pasta: tjsp.cposg(ids, retomada=pasta),
        baixar=lambda ids, pasta: tjsp.cposg_download(ids, retomada=pasta),
        ler=tjsp.cposg_parse, aviso="nao_encontrado", normalizar=_na_ordem_de_ids, conferir=conferir, chave="processo",
    )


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
