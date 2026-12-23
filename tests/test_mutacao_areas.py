"""Gate: os testes e os ``fora`` das áreas de ``scripts/mutacao.py`` existem.

O ``--deselect`` de um nó que não existe passa calado: o teste renomeado volta a rodar na área e, se lê o
fonte, trava a rodada antes do primeiro mutante (``failed to collect stats``). O arquivo que saiu de
``testes`` tira da área os mutantes que só ele matava.
"""

import ast
from pathlib import Path

import pytest

from tests._tooling import carregar_script

# Marcador gate: análise estática, roda no CI só na perna de cobertura (CONTRIBUTING.md, Testes e CI).
pytestmark = pytest.mark.gate

RAIZ = Path(__file__).resolve().parents[1]


def _existe(caminho: str) -> bool:
    """``caminho`` é um arquivo ou diretório da raiz, ou ``arquivo::teste`` com o teste no nível do módulo."""
    arquivo, _, no = caminho.partition("::")
    if not (RAIZ / arquivo).exists():
        return False
    if not no:
        return True
    funcoes = {
        definicao.name
        for definicao in ast.parse((RAIZ / arquivo).read_text(encoding="utf-8")).body
        if isinstance(definicao, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    return no.split("[", 1)[0] in funcoes


def test_todo_teste_e_todo_fora_das_areas_existe():
    areas = carregar_script("mutacao_areas", RAIZ / "scripts" / "mutacao.py").AREAS

    ausentes = [
        f"{nome}.{chave}: {caminho}"
        for nome, area in areas.items()
        for chave in ("testes", "fora")
        for caminho in area[chave]
        if not _existe(caminho)
    ]

    assert ausentes == []


def test_existe_reprova_arquivo_e_no_que_sairam():
    assert _existe("tests/test_mutacao_areas.py")
    assert _existe("tests/test_mutacao_areas.py::test_todo_teste_e_todo_fora_das_areas_existe")
    assert _existe("tests/test_mutacao_areas.py::test_existe_reprova_arquivo_e_no_que_sairam[parametro]")
    assert not _existe("tests/nao_existe.py")
    assert not _existe("tests/test_mutacao_areas.py::test_que_saiu")
