"""Regras do schema ``InputCJSGTJPR`` que valem só para o TJPR.

A recusa pelo método público, sem rede, fica em ``test_cjsg_corte_idh_contract.py``.
"""
from __future__ import annotations

import pytest

from juscraper.courts.tjpr.schemas import InputCJSGTJPR


@pytest.mark.parametrize("valor", ["sim", "false", 1, 0, None])
def test_incluir_corte_idh_que_nao_e_bool_e_recusado(valor):
    """O parser usa a verdade do Python: ``"false"`` ligaria a opção. ``TypeError``, como antes do schema."""
    with pytest.raises(TypeError, match="incluir_corte_idh deve ser bool"):
        InputCJSGTJPR(pesquisa="dano moral", incluir_corte_idh=valor)


@pytest.mark.parametrize("valor", [True, False])
def test_incluir_corte_idh_bool_passa(valor):
    assert InputCJSGTJPR(pesquisa="dano moral", incluir_corte_idh=valor).incluir_corte_idh is valor
