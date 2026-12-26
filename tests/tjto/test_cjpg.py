"""Integração do ``cjpg`` do TJTO: 1 POST (o limite do WAF está em ``test_cjsg.py``)."""
import pytest

from juscraper.courts.tjto.client import TJTOScraper
from juscraper.courts.tjto.download import RESULTS_PER_PAGE

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


def test_cjpg_primeira_pagina():
    df = TJTOScraper().cjpg("dano moral", paginas=1)
    assert {"processo", "classe", "relator", "data_julgamento"}.issubset(df.columns)
    # Menos que a página cheia só pelas poucas sentenças de turma recursal, que ficam de fora.
    assert 0.9 * RESULTS_PER_PAGE < len(df) <= RESULTS_PER_PAGE
    assert "TURMAS RECURSAIS" not in set(df["competencia"])
    assert df["uuid"].is_unique
    # No 1º grau o portal rotula o magistrado como "Juiz"; a coluna relator vem dele.
    assert (df["relator"].str.len() > 0).all()
