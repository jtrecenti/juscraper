"""Regras de ``tribunal`` e ``numero_processo`` nos schemas do DataJud.

A recusa pelo método público, sem rede, fica em ``test_client_warnings.py`` e
``test_contar_processos.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.aggregators.datajud.schemas import InputContarProcessosDataJud, InputListarProcessosDataJud

_SCHEMAS = [InputListarProcessosDataJud, InputContarProcessosDataJud]


@pytest.mark.parametrize("schema", _SCHEMAS)
@pytest.mark.parametrize("campos", [{}, {"tribunal": ""}, {"numero_processo": []}, {"ano_ajuizamento": 2023}])
def test_sem_tribunal_nem_numero_e_recusado(schema, campos):
    with pytest.raises(ValidationError, match=r"especificar 'tribunal' \(sigla\) ou 'numero_processo'"):
        schema(**campos)


@pytest.mark.parametrize("schema", _SCHEMAS)
def test_sigla_sem_alias_e_recusada(schema):
    with pytest.raises(ValidationError, match="'XPTO' não encontrado nos mappings do DataJud"):
        schema(tribunal="XPTO")


@pytest.mark.parametrize("schema", _SCHEMAS)
@pytest.mark.parametrize(
    "campos",
    [{"tribunal": "TJSP"}, {"tribunal": "tre-sp"}, {"numero_processo": "0000000-00.0000.8.26.0000"}],
)
def test_sigla_mapeada_ou_numero_passa(schema, campos):
    schema(**campos)


@pytest.mark.parametrize("schema", _SCHEMAS)
@pytest.mark.parametrize("valor", [[""], ["123", " "], ["123", None]])
def test_assunto_recusa_item_vazio(schema, valor):
    with pytest.raises(ValidationError, match="assunto não aceita item vazio"):
        schema(tribunal="TJSP", assunto=valor)


@pytest.mark.parametrize("schema", _SCHEMAS)
@pytest.mark.parametrize("campo", ["assunto", "tipos_movimentacao", "movimentos_codigo"])
def test_filtros_de_lista_vazios_viram_none(schema, campo):
    assert getattr(schema(tribunal="TJSP", **{campo: []}), campo) is None


@pytest.mark.parametrize("schema", _SCHEMAS)
@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("tipos_movimentacao", ["sentenca", " "]),
        ("tipos_movimentacao", ["sentenca", None]),
        ("movimentos_codigo", [193, None]),
        ("movimentos_codigo", [193, float("nan")]),
    ],
)
def test_movimentos_recusam_item_vazio(schema, campo, valor):
    with pytest.raises(ValidationError, match=f"{campo} não aceita item vazio"):
        schema(tribunal="TJSP", **{campo: valor})
