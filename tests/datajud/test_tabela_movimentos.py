"""``tabela_movimentos``: uma linha por movimento, com o agente e o ramo da tabela do CNJ (#1575)."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
import pytest

import juscraper as jus
from juscraper.aggregators.datajud.arvore_tpu import AGENTES, LUGARES, MOVIMENTOS
from juscraper.aggregators.datajud.parse import parse_datajud_api_response, tabela_vazia
from juscraper.aggregators.datajud.tabelas import COLUNAS_MOVIMENTOS
from tests._helpers import load_sample


def _tabela(*listas: Any) -> pd.DataFrame:
    """A tabela de um registro por lista de movimentos."""
    processos = pd.DataFrame([
        {"id": f"r{n}", "tribunal": "TJES", "grau": "G1", "processo": f"p{n}", "movimentos": lista}
        for n, lista in enumerate(listas)
    ])
    return jus.scraper("datajud").tabela_movimentos(processos)


def test_uma_linha_por_movimento_da_resposta_da_api():
    resposta = json.loads(load_sample("datajud", "listar_processos/single_page_com_movs.json"))
    processos = parse_datajud_api_response(resposta, mostrar_movs=True)

    tabela = jus.scraper("datajud").tabela_movimentos(processos)

    assert tuple(tabela.columns) == COLUNAS_MOVIMENTOS
    assert tabela["codigo"].tolist() == [26, 51, 12164]
    assert tabela["agente"].tolist() == ["Serventuário", "Serventuário", "Magistrado"]
    assert tabela["ramo"].tolist() == ["Distribuidor", "Escrivão/Diretor de Secretaria/Secretário Jurídico", "Decisão"]
    assert tabela.loc[1, "complementos"] == "tipo_de_conclusao: para decisão"
    assert tabela["complementos"].isna().tolist() == [False, False, True]
    assert set(tabela["processo"]) == set(processos["processo"])


def test_hora_fica_como_a_api_grava_sem_converter_do_utc():
    tabela = _tabela([{"codigo": 219, "nome": "Procedência", "dataHora": "2025-03-11T00:30:00.000Z"}])
    assert tabela.loc[0, "data"] == date(2025, 3, 11)
    assert tabela.loc[0, "data_hora"] == datetime.fromisoformat("2025-03-11T00:30")


def test_movimentos_saem_em_ordem_de_data_dentro_do_processo():
    fora_de_ordem = [
        {"codigo": 51},
        {"codigo": 219, "dataHora": "2025-03-11T10:00:00.000Z"},
        {"codigo": 26, "dataHora": "2024-01-02T10:00:00.000Z"},
    ]
    tabela = _tabela(fora_de_ordem, fora_de_ordem)
    assert tabela["processo"].tolist() == ["p0"] * 3 + ["p1"] * 3
    assert tabela["codigo"].tolist() == [26, 219, 51] * 2


def test_mesmo_instante_desempata_pelo_codigo():
    juntos = [{"codigo": codigo, "dataHora": "2025-03-11T10:00:00.000Z"} for codigo in (239, 237)]
    assert _tabela(juntos, juntos[::-1])["codigo"].tolist() == [237, 239] * 2


def test_orgao_do_movimento_sai_pelo_nome():
    tabela = _tabela([{"codigo": 26, "orgaoJulgador": {"codigo": 1, "nome": "1ª VARA"}}, {"codigo": 51}])
    assert tabela["orgao_julgador"].tolist() == ["1ª VARA", None]


def test_resposta_sem_movimentos_em_nenhum_registro_sai_vazia():
    resposta = {"hits": {"hits": [{"_source": {"numeroProcesso": "10004132220178260415"}}]}}
    processos = parse_datajud_api_response(resposta, mostrar_movs=True)
    assert jus.scraper("datajud").tabela_movimentos(processos).empty


def test_movimento_sem_nome_usa_o_da_tabela_e_sem_codigo_fica_sem_agente():
    tabela = _tabela([
        {"codigo": 219, "nome": "", "dataHora": "2025-01-01T10:00:00.000Z"},
        {"dataHora": "2025-01-02T10:00:00.000Z"},
        {"codigo": 999999, "nome": "Próprio do tribunal", "dataHora": "2025-01-03T10:00:00.000Z"},
    ])
    assert tabela.loc[0, "movimento"] == "Procedência"
    assert tabela["codigo"].dtype == "Int64"
    assert tabela["codigo"].isna().tolist() == [False, True, False]
    assert tabela.loc[2, "movimento"] == "Próprio do tribunal"
    assert tabela.loc[[1, 2], ["agente", "ramo"]].isna().all(axis=None)


def test_registro_sem_movimentos_nao_tem_linha_e_o_ndarray_do_parquet_vale():
    movimento = {"codigo": 26, "dataHora": "2024-01-02T10:00:00.000Z", "complementosTabelados": np.array([])}
    tabela = _tabela(None, float("nan"), [], np.array([movimento], dtype=object))
    assert tabela["processo"].tolist() == ["p3"]


@pytest.mark.parametrize("vazia", [tabela_vazia(), pd.DataFrame()])
def test_tabela_vazia_sai_vazia_com_as_colunas(vazia):
    tabela = jus.scraper("datajud").tabela_movimentos(vazia)
    assert tabela.empty
    assert tuple(tabela.columns) == COLUNAS_MOVIMENTOS


def test_tabela_sem_movimentos_diz_como_pedir():
    with pytest.raises(ValueError, match="mostrar_movs=True"):
        jus.scraper("datajud").tabela_movimentos(pd.DataFrame({"processo": ["p"]}))


def test_movimentos_em_texto_dizem_a_causa():
    with pytest.raises(TypeError, match="CSV"):
        _tabela("[{'codigo': 26}]")


def test_toda_a_tabela_do_cnj_chega_a_uma_das_raizes():
    assert len(MOVIMENTOS) + len(AGENTES) == len(LUGARES) == 976
    assert {lugar.agente for lugar in LUGARES.values()} == {"Magistrado", "Serventuário"}
    assert all(LUGARES[codigo].ramo for codigo in MOVIMENTOS)
