"""Teste ao vivo do ``cjpg`` do TRF4: as sentenças das varas federais (279 em 26/12/2026)."""
from __future__ import annotations

import pytest

import juscraper as jus


@pytest.mark.integration
def test_cjpg_e_os_filtros_dele() -> None:
    """A busca inteira cabe numa página, e os filtros de uma sentença trazem só as dela."""
    trf4 = jus.scraper("trf4")
    todas = trf4.cjpg("")
    assert len(todas) > 100
    assert todas["id_jurisprudencia"].is_unique
    assert set(todas["tipo_documento"]) == {"Sentença"}
    assert todas["inteiro_teor"].str.len().min() > 100

    linha = todas.dropna(subset=["processo", "classe", "relator", "orgao_julgador"]).iloc[0]
    da_vara = trf4.cjpg("", classe=linha["classe"], relator=linha["relator"], orgao_julgador=linha["orgao_julgador"])
    assert 0 < len(da_vara) < len(todas)
    for coluna in ("classe", "relator", "orgao_julgador"):
        assert set(da_vara[coluna].str.casefold()) == {linha[coluna].casefold()}

    assert set(trf4.cjpg("", processo=linha["processo"])["processo"]) == {linha["processo"]}
