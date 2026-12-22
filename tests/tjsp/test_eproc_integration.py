"""``fonte="eproc"`` e ``fonte="ambos"`` no ``cjpg`` e no ``cjsg`` do TJSP, contra o eproc de verdade.

As buscas são de dias já publicados (dezembro de 2026) e pequenas: a maior,
de dois dias no Colégio Recursal, tem cerca de 200 decisões e passa pela
divisão por data e por órgão julgador.
"""
from __future__ import annotations

from typing import Any

import pytest

from juscraper.courts.tjsp.client import TJSPScraper

pytestmark = pytest.mark.integration

COLEGIO: dict[str, Any] = {
    "pesquisa": "plano de saúde", "baixar_sg": False,
    "data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "05/12/2026",
}
DIA: dict[str, Any] = {"data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "01/12/2026"}


def test_cjsg_no_colegio_recursal_traz_o_total_contado(tjsp: TJSPScraper):
    total = tjsp.cjsg(fonte="eproc", count_only=True, **COLEGIO)
    df = tjsp.cjsg(fonte="eproc", **COLEGIO)
    assert total > 0
    assert len(df) == df["id_jurisprudencia"].nunique() == total
    assert set(df["fonte"]) == {"eproc"}
    assert df["processo"].notna().all()


def test_cjsg_acima_de_100_divide_e_traz_todas(tjsp: TJSPScraper):
    busca: dict[str, Any] = {**COLEGIO, "pesquisa": "dano moral", "data_julgamento_fim": "02/12/2026"}
    total = tjsp.cjsg(fonte="eproc", count_only=True, **busca)
    df = tjsp.cjsg(fonte="eproc", **busca)
    assert total > 100
    assert len(df) == df["id_jurisprudencia"].nunique() == total


def test_cjpg_no_primeiro_grau(tjsp: TJSPScraper):
    df = tjsp.cjpg("usucapião", fonte="eproc", **DIA)
    assert len(df) > 0
    assert df["id_processo"].notna().all()
    assert df["vara"].notna().all()
    assert set(df["data_julgamento"]) == {"01/12/2026"}


def test_ambos_soma_as_duas_fontes(tjsp: TJSPScraper):
    no_esaj = tjsp.cjpg("usucapião", count_only=True, **DIA)
    no_eproc = tjsp.cjpg("usucapião", fonte="eproc", count_only=True, **DIA)
    assert tjsp.cjpg("usucapião", fonte="ambos", count_only=True, **DIA) == no_esaj + no_eproc


def test_cjsg_download_e_parse_do_eproc(tjsp: TJSPScraper, tmp_path):
    pasta = tjsp.cjsg_download(fonte="eproc", diretorio=tmp_path, **COLEGIO)
    df = tjsp.cjsg_parse(pasta)
    assert len(df) > 0
    assert set(df["fonte"]) == {"eproc"}
