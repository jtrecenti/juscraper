"""Regras do schema ``InputListarComunicacoesComunicaCNJ``.

A recusa pelo método público, sem rede, fica em ``test_listar_comunicacoes_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.aggregators.comunica_cnj.schemas import InputListarComunicacoesComunicaCNJ


@pytest.mark.parametrize(
    "campos",
    [
        {},
        {"pesquisa": "   "},
        {"numero_processo": ""},
        {"numero_processo": "abc"},
        {"pesquisa": "", "numero_processo": "-."},
    ],
)
def test_sem_pesquisa_nem_numero_com_digitos_e_recusado(campos):
    with pytest.raises(ValidationError, match="informe pesquisa, numero_processo ou os dois"):
        InputListarComunicacoesComunicaCNJ(**campos)


@pytest.mark.parametrize(
    "campos",
    [
        {"pesquisa": "resolucao"},
        {"numero_processo": "0000000-00.0000.0.00.0000"},
        {"pesquisa": "resolucao", "numero_processo": "00000000000000000000"},
    ],
)
def test_pesquisa_ou_numero_basta(campos):
    InputListarComunicacoesComunicaCNJ(**campos)
