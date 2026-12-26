"""As datas do ``cjsg`` e do ``cjpg`` do eSAJ saem em ``date``, e a que falta, ``NaT`` (#1272).

Até a 0.7.0 saíam em texto (``"28/11/2026"``), que ordena pelo dia e não casa
com a coluna ``date`` dos demais tribunais. Uma página real de cada tribunal da
família em que o formato aparece: o ``cjsg`` em TJSP, TJAC, TJAL, TJAM, TJCE e
TJMS, e o ``cjpg`` em TJSP e TJMS.
"""
import re
from datetime import date

import pandas as pd
import pytest

from juscraper.courts._esaj.cjpg_parse import cjpg_parse_single
from juscraper.courts._esaj.parse import cjsg_parse_manager, cjsg_parse_single_page
from tests._helpers import caminho_do_sample, load_sample_bytes


def _tipos(serie: pd.Series) -> set[type]:
    """Os tipos das células, com ``NaT`` à parte (ele é subclasse de ``datetime``)."""
    return {type(valor) for valor in serie if valor is not pd.NaT}


@pytest.mark.parametrize("sigla", ["tjsp", "tjac", "tjal", "tjam", "tjce", "tjms"])
def test_cjsg_entrega_as_datas_em_date(sigla):
    df = cjsg_parse_single_page(caminho_do_sample(sigla, "cjsg/results_normal_page_01.html"))

    assert len(df) > 0
    for coluna in ("data_julgamento", "data_publicacao"):
        assert _tipos(df[coluna]) == {date}, coluna


@pytest.mark.parametrize("sigla", ["tjsp", "tjms"])
def test_cjpg_entrega_a_disponibilizacao_em_date(sigla):
    df = cjpg_parse_single(caminho_do_sample(sigla, "cjpg/results_normal_page_01.html"))

    assert len(df) > 0
    assert _tipos(df["data_disponibilizacao"]) == {date}


def test_data_ausente_sai_nat():
    """O 30/12/1899 que o eSAJ grava no lugar da data que falta sai ``NaT``, como nos demais tribunais."""
    cjsg = cjsg_parse_single_page(caminho_do_sample("tjms", "cjsg/monocratica_single_page.html"))
    cjpg = cjpg_parse_single(caminho_do_sample("tjsp", "cjpg/disponibilizacao_1899.html"))

    assert sum(valor is pd.NaT for valor in cjsg["data_julgamento"]) == 1
    assert any(valor is pd.NaT for valor in cjpg["data_disponibilizacao"])
    assert _tipos(cjsg["data_julgamento"]) == {date}


def test_coluna_de_data_toda_vazia_sai_nat_na_pasta_como_na_pagina(tmp_path):
    """Com uma página sem o rótulo da publicação e outra só com datas ausentes, a coluna sai ``NaT``, e não ``None``."""
    pagina = load_sample_bytes("tjac", "cjsg/results_normal_page_01.html").decode("utf-8")
    rotulo = re.compile(r"(<strong>\s*Data de publicação:\s*</strong>)\s*\d{2}/\d{2}/\d{4}")
    sem_data, n_datas = rotulo.subn(r"\1 30/12/1899", pagina)
    sem_rotulo, n_rotulos = rotulo.subn("", pagina)
    assert n_datas == n_rotulos > 0
    (tmp_path / "cjsg_00001.html").write_text(sem_data, encoding="utf-8")
    (tmp_path / "cjsg_00002.html").write_text(sem_rotulo, encoding="utf-8")

    df = cjsg_parse_manager(tmp_path)

    assert len(df) == 2 * len(cjsg_parse_single_page(tmp_path / "cjsg_00001.html"))
    assert all(valor is pd.NaT for valor in df["data_publicacao"])
