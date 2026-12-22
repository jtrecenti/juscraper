"""Regras do schema ``InputCJSGTJBA`` que valem só para o TJBA."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjba.schemas import InputCJSGTJBA


@pytest.mark.parametrize("campo", ["orgaos", "relatores", "classe"])
@pytest.mark.parametrize("valor", [[""], ["Fulano", " "], ["Fulano", None]])
def test_item_vazio_na_lista_e_recusado(campo, valor):
    """O GraphQL recebia o item vazio na lista; ``[""]`` ia como filtro por nada."""
    with pytest.raises(ValidationError, match=f"{campo} não aceita item vazio"):
        InputCJSGTJBA(pesquisa="x", **{campo: valor})


@pytest.mark.parametrize("campo", ["orgaos", "relatores", "classe"])
def test_lista_vazia_e_sem_filtro(campo):
    assert getattr(InputCJSGTJBA.model_validate({"pesquisa": "x", campo: []}), campo) is None
