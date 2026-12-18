"""Regras do schema ``InputCJSGTJPI`` que valem so para o TJPI."""
from __future__ import annotations

import unicodedata

import pytest
from pydantic import ValidationError

from juscraper.courts.tjpi.schemas import InputCJSGTJPI


@pytest.mark.parametrize(
    "filtros",
    [
        {},
        {"tipo": "Acórdão"},
        {"classe": "AGRAVO DE INSTRUMENTO"},
        {"orgao": "1ª Câmara Especializada Cível"},
        {"data_julgamento_inicio": "2025-01-01", "data_julgamento_fim": "2025-01-31"},
    ],
    ids=["sem-filtro", "tipo", "classe", "orgao", "datas"],
)
@pytest.mark.parametrize("pesquisa", ["", "   "], ids=["vazia", "espacos"])
def test_tjpi_exige_termo_mesmo_com_filtros(pesquisa, filtros):
    """Sem termo, o portal devolve só a moldura da página, também com cada filtro (01/12/2026)."""
    with pytest.raises(ValidationError, match="TJPI cjsg: informe pesquisa"):
        InputCJSGTJPI(pesquisa=pesquisa, **filtros)


def test_tjpi_aceita_termo():
    assert InputCJSGTJPI(pesquisa="dano").pesquisa == "dano"


@pytest.mark.parametrize("tipo", ["acórdão", "Acordão", "Decisão", "Tese"])
def test_tjpi_recusa_tipo_fora_das_opcoes_do_portal(tipo):
    """O portal compara o valor exato: fora das opções do formulário, dava 0 resultados sem erro (17/12/2026)."""
    with pytest.raises(ValidationError, match="tipo"):
        InputCJSGTJPI(pesquisa="dano moral", tipo=tipo)


@pytest.mark.parametrize(
    ("antigo", "novo"),
    [("Acordao", "Acórdão"), ("Decisao Terminativa", "Decisão Terminativa"), ("Sumula", "Súmula")],
)
def test_tjpi_troca_tipo_sem_acento_da_docstring_antiga_com_aviso(antigo, novo):
    """Os valores sem acento que a docstring indicava viram os do portal, com ``DeprecationWarning``."""
    with pytest.warns(DeprecationWarning, match=novo):
        assert InputCJSGTJPI(pesquisa="dano moral", tipo=antigo).tipo == novo


def test_tjpi_aceita_tipo_em_forma_decomposta():
    """Acento em forma decomposta (NFD), como vem de alguns teclados e arquivos, vale o mesmo."""
    decomposto = unicodedata.normalize("NFD", "Acórdão")
    assert InputCJSGTJPI.model_validate({"pesquisa": "dano moral", "tipo": decomposto}).tipo == "Acórdão"
