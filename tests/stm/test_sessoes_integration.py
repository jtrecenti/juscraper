"""Testes ao vivo das sessões de julgamento e das pautas do STM no eproc de 2º grau (precisam de rede).

O eproc de 2º grau não fica atrás do WAF da Consulta Judicial Unificada.
Rodar com ``uv run pytest tests/stm/test_sessoes_integration.py -m integration``.
"""
import pytest

import juscraper as jus

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def stm():
    return jus.scraper("stm")


@pytest.fixture(scope="module")
def sessoes_2024(stm):
    return stm.listar_sessoes(data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/12/2024")


def test_listar_sessoes_de_um_ano_ao_vivo(sessoes_2024):
    """As sessões de 2024 cabem numa página: todas no ano, sem repetição, da mais antiga para a mais recente."""
    assert len(sessoes_2024) > 30
    assert sessoes_2024["id_sessao"].is_unique
    datas = sessoes_2024["data_sessao"]
    assert datas.map(lambda d: d.year == 2024).all()
    assert datas.is_monotonic_increasing
    assert sessoes_2024["url_pauta"].str.startswith("https://eproc2g.stm.jus.br/").all()


def test_listar_sessoes_sem_data_cabe_numa_pagina_ao_vivo(stm):
    """Sem data, todas as sessões desde agosto de 2022 vêm num pedido só (308 em 25/12/2026)."""
    brutos = stm.listar_sessoes_download()
    df = stm.listar_sessoes_parse(brutos)

    assert len(brutos) == 1
    assert len(df) == brutos[0]["recordsTotal"] >= 308
    assert df["id_sessao"].is_unique
    assert df["data_sessao"].min().isoformat() == "2022-08-01"


def test_pautas_ao_vivo(stm, sessoes_2024):
    """A pauta das duas primeiras sessões de 2024: processos CNJ da Justiça Militar da União, em ordem."""
    ids = sessoes_2024["id_sessao"].head(2).tolist()

    df = stm.pautas(ids)

    assert set(df["id_sessao"]) == set(ids)
    assert df["motivo_falha"].isna().all()
    assert df["processo"].str.fullmatch(r"\d{7}-\d{2}\.\d{4}\.7\.\d{2}\.\d{4}").all()
    for _, pauta in df.groupby("id_sessao"):
        assert pauta["ordem"].tolist() == list(range(1, len(pauta) + 1))
