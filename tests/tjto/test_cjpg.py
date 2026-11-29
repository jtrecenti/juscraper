"""Integração do ``cjpg`` do TJTO: 1 POST (o limite do WAF está em ``test_cjsg.py``)."""
import pytest

from juscraper.courts.tjto.client import TJTOScraper

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


def test_cjpg_primeira_pagina():
    scraper = TJTOScraper()
    brutos = scraper.cjpg_download("dano moral", paginas=1)
    df = scraper.cjpg_parse(brutos)
    assert len(brutos) == 1
    assert {"processo", "classe", "relator", "data_julgamento"}.issubset(df.columns)
    assert len(df) == 20
    assert df["uuid"].is_unique
