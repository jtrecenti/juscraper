"""Regras do schema ``InputCJSGTRF3`` que valem só para o TRF3.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``;
a recusa pelo método público, em ``test_cjsg_filters_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3


@pytest.mark.parametrize("caso", ["☃", " ☃ ☃ "])
def test_sistema_interamericano_sem_letra_nem_numero_e_recusado(caso):
    with pytest.raises(ValidationError, match="não tem letra nem número"):
        InputCJSGTRF3(pesquisa="", sistema_interamericano=caso)


@pytest.mark.parametrize(
    ("caso", "esperado"),
    [("Gomes Lund", "Gomes Lund"), ("“Guerrilha do Araguaia”", "“Guerrilha do Araguaia”"), ("3", 3), ("   ", "   ")],
)
def test_sistema_interamericano_valido_passa(caso, esperado):
    """Trecho com letra ou número passa como veio; dígitos são o ID; só espaços é filtro não informado."""
    assert InputCJSGTRF3(pesquisa="", sistema_interamericano=caso).sistema_interamericano == esperado
