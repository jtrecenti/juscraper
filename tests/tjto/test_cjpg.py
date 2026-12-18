"""Integração do ``cjpg`` do TJTO: 1 POST (o limite do WAF está em ``test_cjsg.py``)."""
import pytest

from juscraper.courts.tjto.client import TJTOScraper

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


def test_cjpg_primeira_pagina():
    df = TJTOScraper().cjpg("dano moral", paginas=1)
    assert {"processo", "classe", "relator", "data_julgamento"}.issubset(df.columns)
    assert len(df) == 20
    assert df["uuid"].is_unique
    # No 1º grau o portal rotula o magistrado como "Juiz"; a coluna relator vem dele.
    assert (df["relator"].str.len() > 0).all()
