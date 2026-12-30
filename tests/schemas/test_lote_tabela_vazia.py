"""O download em lote recebe a tabela do cjsg/cjpg sem resultado e devolve a tabela vazia.

A busca sem resultado do eSAJ sai como ``pd.DataFrame()``, de forma ``(0, 0)``,
sem as colunas que o lote lê. Passá-la ao lote
(``tjsp.baixar_acordaos(tjsp.cjsg("termo sem resultado"))``) devolve a tabela
sem linhas, com a coluna do caminho e ``motivo_falha``, sem pedido nem aviso.
Os casos saem do registro: todo download em lote que lê a tabela de um
endpoint (cjsg, cjpg) entra aqui. Que a busca vazia real de cada tribunal sai
nessa forma é conferido em ``test_output_columns.py``, que passa os samples
sem linhas (``no_results.html``, ``post_initial.html``) pelo lote.
"""
from __future__ import annotations

import warnings

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.failures import COLUNA_MOTIVO_FALHA
from tests.schemas._registro import (
    _COM_BAIXAR_ACORDAOS,
    _COM_BAIXAR_ACORDAOS_POR_PROCESSO,
    _COM_BAIXAR_SENTENCAS,
    OUTPUT_SCHEMAS,
    lote_do_endpoint,
    raspadores,
)

CASOS = sorted(
    (sigla, endpoint, lote.coluna_caminho)
    for sigla, endpoint in OUTPUT_SCHEMAS
    if (lote := lote_do_endpoint(raspadores()[sigla], endpoint)) and lote.origem in ("cjsg", "cjpg")
)


def test_casos_cobrem_os_lotes_sobre_cjsg_e_cjpg():
    assert {(sigla, endpoint) for sigla, endpoint, _ in CASOS} == {
        *((sigla, "baixar_acordaos") for sigla in _COM_BAIXAR_ACORDAOS),
        *((sigla, "baixar_acordaos_por_processo") for sigla in _COM_BAIXAR_ACORDAOS_POR_PROCESSO),
        *((sigla, "baixar_sentencas") for sigla in _COM_BAIXAR_SENTENCAS),
        ("stm", "baixar_inteiros_teores"),
        ("tjba", "baixar_acordaos"),
        ("tjgo", "baixar_acordaos"),
        ("tjmg", "baixar_acordaos"),
        ("tjmg", "baixar_sentencas"),
        ("tjrj", "baixar_acordaos"),
        ("tjsc", "baixar_acordaos"),
        ("tjto", "baixar_acordaos"),
        ("tjpr", "baixar_acordaos"),
        ("trf2", "baixar_acordaos"),
        ("trf3", "baixar_acordaos"),
        ("trf4", "baixar_acordaos"),
        ("tjpb", "baixar_acordaos"),
        ("tjpi", "baixar_acordaos"),
    }


@pytest.mark.parametrize(("sigla", "endpoint", "coluna_caminho"), CASOS)
def test_tabela_do_cjsg_ou_cjpg_sem_resultado_sai_vazia_sem_pedido(sigla, endpoint, coluna_caminho, mocker):
    raspador = jus.scraper(sigla)
    pedido = mocker.patch.object(raspador.session, "request", side_effect=AssertionError("pedido ao tribunal"))

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = getattr(raspador, endpoint)(pd.DataFrame())

    assert df.empty
    assert list(df.columns) == [coluna_caminho, COLUNA_MOTIVO_FALHA]
    pedido.assert_not_called()
