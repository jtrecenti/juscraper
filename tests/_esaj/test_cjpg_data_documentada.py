"""O filtro de data do ``cjpg`` do eSAJ é o da disponibilização, apesar do nome ``data_julgamento_*`` (#1469)."""
from __future__ import annotations

import inspect

import pytest

import juscraper as jus


@pytest.mark.parametrize("tribunal", ["tjsp", "tjms"])
def test_cjpg_diz_que_a_data_e_a_da_disponibilizacao(tribunal):
    raspador = jus.scraper(tribunal)
    abertura = "\n\n".join((inspect.getdoc(raspador.cjpg) or "").split("\n\n")[:2])

    assert "data_disponibilizacao" in abertura
    for campo in ("data_julgamento_inicio", "data_julgamento_fim"):
        assert "data_disponibilizacao" in (raspador.INPUT_CJPG.model_fields[campo].description or "")
