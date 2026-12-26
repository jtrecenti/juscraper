"""Regras do schema ``InputCJSGTJRJ`` que valem so para o TJRJ.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``.
"""
from __future__ import annotations

from typing import get_args

import pytest
from pydantic import ValidationError

from juscraper.courts.tjrj.download import extract_select_options
from juscraper.courts.tjrj.schemas import InputCJSGTJRJ
from tests._helpers import load_sample


def test_tjrj_competencia_e_origem_batem_com_os_seletores_do_ejuris():
    """Origens do form inicial; competências da origem padrão e da Turma Recursal (#207)."""
    def opcoes(html: str, campo: str) -> set[str]:
        valores = extract_select_options(html, campo)
        assert valores, campo
        return set(valores)

    inicial = load_sample("tjrj", "cjsg/post_initial.html")
    turma_recursal = load_sample("tjrj", "cjsg/postback_origem_turma_recursal.html")
    campos = InputCJSGTJRJ.model_fields
    literal_origem, nenhum = get_args(campos["origem"].annotation)
    assert nenhum is type(None)
    assert set(get_args(literal_origem)) == opcoes(inicial, "cmbOrigem")
    # ``competencia`` e ``Literal[...] | None``: ``None`` busca todas.
    literal_competencia, nenhum = get_args(campos["competencia"].annotation)
    assert nenhum is type(None)
    assert set(get_args(literal_competencia)) == (
        opcoes(inicial, "cmbCompetencia") | opcoes(turma_recursal, "cmbCompetencia")
    )


@pytest.mark.parametrize(
    "filtros",
    [{}, {"ano_inicio": 1990, "ano_fim": 2026}, {"magistrado_codigo": "123"}, {"orgao_codigo": "456"}],
    ids=["sem-filtro", "anos", "magistrado", "orgao"],
)
@pytest.mark.parametrize("pesquisa", ["", "   "], ids=["vazia", "espacos"])
def test_tjrj_exige_pesquisa_livre(pesquisa, filtros):
    """Sem "Pesquisa Livre", o servidor devolve o formulário sem registrar a busca (30/11/2026)."""
    with pytest.raises(ValidationError, match=r'TJRJ cjsg: informe pesquisa\..*"Pesquisa Livre"'):
        InputCJSGTJRJ(pesquisa=pesquisa, **filtros)


@pytest.mark.parametrize("campo", ["magistrado_codigo", "orgao_codigo"])
def test_tjrj_recusa_codigos_separados_por_virgula(campo):
    """O portal separa os códigos com ";"; com vírgula ou com o nome, responde HTTP 500 em toda tentativa (12/2026)."""
    with pytest.raises(ValidationError, match='separe os codigos com ";"'):
        InputCJSGTJRJ.model_validate({"pesquisa": "dano moral", campo: "13772,16602"})
    with pytest.raises(ValidationError, match="pelo codigo, e nao pelo nome"):
        InputCJSGTJRJ.model_validate({"pesquisa": "dano moral", campo: "13772;PRIMEIRA CÂMARA CÍVEL"})
    aceito = InputCJSGTJRJ.model_validate({"pesquisa": "dano moral", campo: "13772;16602"})
    assert getattr(aceito, campo) == "13772;16602"
