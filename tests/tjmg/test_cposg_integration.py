"""Live integration tests for TJMG ``cposg`` and ``vinculos`` (hit ``www4.tjmg.jus.br``)."""
from __future__ import annotations

import pytest

import juscraper as jus


@pytest.mark.integration
def test_cposg_live_returns_advogados():
    df = jus.scraper("tjmg").cposg("5000344-57.2025.8.13.0461")

    assert len(df) >= 1
    partes = df.iloc[0]["partes"]
    assert partes
    assert any(p["advogados"] for p in partes)


@pytest.mark.integration
def test_vinculos_live_vai_do_principal_ao_agravo_e_volta():
    principal, agravo = "5000090-53.2021.8.13.0064", "0772240-74.2021.8.13.0000"

    df = jus.scraper("tjmg").vinculos([principal, agravo])

    do_principal, do_agravo = df[df["id_cnj"] == principal], df[df["id_cnj"] == agravo]
    assert agravo in set(do_principal.loc[do_principal["sentido"] == "derivado", "processo_vinculado"])
    assert do_agravo.loc[do_agravo["sentido"] == "principal", "processo_vinculado"].tolist() == [principal]
