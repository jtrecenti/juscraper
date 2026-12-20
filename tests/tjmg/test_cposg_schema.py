"""Regras do schema ``InputCPOSGTJMG``.

A recusa pelo método público, sem rede, fica em ``test_cposg_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjmg.schemas import InputCPOSGTJMG


@pytest.mark.parametrize("id_cnj", ["123", "", " ", "1.0000.26.408376-7/00", "1.0000.26.408376-7/001x"])
def test_numero_solto_sem_17_nem_20_digitos_e_recusado(id_cnj):
    with pytest.raises(ValidationError, match="17 ou 20 dígitos"):
        InputCPOSGTJMG(id_cnj=id_cnj)


def test_item_invalido_da_lista_passa_para_virar_linha():
    """O item inválido da coleção sai ``entrada_invalida`` no ``cposg``, sem recusar a lista."""
    id_cnj = ["0000359-79.2020.8.13.0205", "1.0000.26.408376-7/00"]
    assert InputCPOSGTJMG(id_cnj=id_cnj).id_cnj == id_cnj


@pytest.mark.parametrize(
    ("id_cnj", "guardado"),
    [
        ("0000359-79.2020.8.13.0205", ["0000359-79.2020.8.13.0205"]),
        ("1.0000.26.408376-7/001", ["1.0000.26.408376-7/001"]),
        (["00003597920208130205", "10000264083767001"], ["00003597920208130205", "10000264083767001"]),
    ],
)
def test_cnj_ou_numero_tjmg_passa(id_cnj, guardado):
    assert InputCPOSGTJMG(id_cnj=id_cnj).id_cnj == guardado
