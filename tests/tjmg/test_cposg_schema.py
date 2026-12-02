"""Regras do schema ``InputCPOSGTJMG``.

A recusa pelo método público, sem rede, fica em ``test_cposg_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjmg.schemas import InputCPOSGTJMG


@pytest.mark.parametrize("id_cnj", ["123", ["0000359-79.2020.8.13.0205", "1.0000.26.408376-7/00"], ""])
def test_numero_sem_17_nem_20_digitos_e_recusado(id_cnj):
    with pytest.raises(ValidationError, match=r"CNJ \(20 digitos\) ou numero TJMG \(17 digitos\)"):
        InputCPOSGTJMG(id_cnj=id_cnj)


@pytest.mark.parametrize(
    "id_cnj",
    ["0000359-79.2020.8.13.0205", "1.0000.26.408376-7/001", ["00003597920208130205", "10000264083767001"]],
)
def test_cnj_ou_numero_tjmg_passa(id_cnj):
    assert InputCPOSGTJMG(id_cnj=id_cnj).id_cnj == id_cnj
