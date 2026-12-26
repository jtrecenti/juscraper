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
    assert InputCJSGTRF3(
        pesquisa="x", sistema_interamericano=caso, turmas_recursais=False
    ).sistema_interamericano == esperado


@pytest.mark.parametrize(
    ("campos", "mensagem"),
    [
        (
            {"pesquisa": "x", "data_julgamento_inicio": "01/01/2026", "data_publicacao_fim": "30/06/2026"},
            "um intervalo de datas só",
        ),
        ({"pesquisa": "x", "base": "monocraticas", "ementa": "dano"}, "não aceita o\\(s\\) filtro\\(s\\) ementa"),
        ({"pesquisa": "x", "segundo_grau": False, "legislacao": "lei 9615"}, "legislacao"),
        ({"pesquisa": "   "}, "informe ao menos um de: pesquisa"),
        ({"pesquisa": "", "relator": "   "}, "informe ao menos um de: pesquisa"),
    ],
    ids=["duas-datas", "filtro-sem-campo-na-base", "filtro-so-de-acordaos", "sem-criterio", "so-espacos"],
)
def test_combinacao_que_o_formulario_nao_expressa_e_recusada(campos, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        InputCJSGTRF3(**campos)


@pytest.mark.parametrize(
    "campos",
    [
        {"pesquisa": "x", "data_julgamento_inicio": "01/01/2026"},
        {"pesquisa": "", "relator": "FULANO"},
        {"pesquisa": "", "data_publicacao_inicio": "01/01/2026"},
        {"pesquisa": "x", "base": "monocraticas", "ementa": "   "},
        {"pesquisa": "x", "turmas_recursais": False, "legislacao": "lei 9615"},
    ],
    ids=["uma-data", "so-filtro", "so-data", "filtro-ausente-so-espacos", "filtro-de-acordaos-na-base-certa"],
)
def test_combinacao_que_o_formulario_expressa_passa(campos):
    InputCJSGTRF3(**campos)
