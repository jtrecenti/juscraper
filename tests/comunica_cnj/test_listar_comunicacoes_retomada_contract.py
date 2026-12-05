"""Contrato da ``retomada=`` em ``listar_comunicacoes``: a mesma tabela da coleta sem ela, e nada pedido de novo."""
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from tests._pyarrow import requer_pyarrow
from tests.comunica_cnj.test_listar_comunicacoes_contract import _add_janela, _add_page

pytestmark = [requer_pyarrow, pytest.mark.filterwarnings("ignore::UserWarning")]


@responses.activate
def test_paginas_pedidas_com_retomada_dao_a_mesma_tabela(mocker, tmp_path):
    mocker.patch("time.sleep")
    for pagina in (1, 2):
        _add_page(
            f"listar_comunicacoes/results_normal_page_0{pagina}.json",
            pesquisa="resolucao",
            pagina=pagina,
            itens_por_pagina=10,
        )
    cnj = jus.scraper("comunica_cnj")
    filtros: dict[str, Any] = {"pesquisa": "resolucao", "paginas": range(1, 3), "itens_por_pagina": 10}
    sem_retomada = cnj.listar_comunicacoes(**filtros)

    com_retomada = cnj.listar_comunicacoes(**filtros, retomada=tmp_path)
    pedidos = len(responses.calls)
    de_novo = cnj.listar_comunicacoes(**filtros, retomada=tmp_path)

    pd.testing.assert_frame_equal(com_retomada, sem_retomada)
    pd.testing.assert_frame_equal(de_novo, sem_retomada)
    assert len(responses.calls) == pedidos


@responses.activate
def test_divisao_por_data_com_retomada_da_a_mesma_tabela(mocker, tmp_path):
    mocker.patch("time.sleep")
    _add_janela("results_normal_page_01.json", "2024-06-03", "2026-04-30")
    _add_janela("no_results.json", "2025-05-18", "2026-04-30")
    _add_janela("single_page.json", "2024-06-03", "2025-05-17")
    cnj = jus.scraper("comunica_cnj")
    filtros: dict[str, Any] = {
        "pesquisa": "resolucao",
        "data_disponibilizacao_inicio": "2024-06-03",
        "data_disponibilizacao_fim": "2026-04-30",
    }
    sem_retomada = cnj.listar_comunicacoes(**filtros)

    com_retomada = cnj.listar_comunicacoes(**filtros, retomada=tmp_path)
    pedidos = len(responses.calls)
    de_novo = cnj.listar_comunicacoes(**filtros, retomada=tmp_path)

    pd.testing.assert_frame_equal(com_retomada, sem_retomada)
    pd.testing.assert_frame_equal(de_novo, sem_retomada)
    assert len(responses.calls) == pedidos
