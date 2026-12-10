"""A mesma célula da tabela de entrada dá o mesmo texto no rótulo do lote, no código do eSAJ e no do TSE."""
import ast
import re
from collections import namedtuple
from typing import TypeGuard

import pytest

from juscraper.core.failures import EntradaInvalidaError
from juscraper.core.lote import rotulo_da_linha
from juscraper.courts._esaj.acordao import codigo_da_linha
from juscraper.courts.tse.download import normalizar_codigo_decisao
from tests._ast_do_pacote import arvores_do_pacote, nome_de, nos_da_arvore
from tests.core.test_celula import CELULAS

Linha = namedtuple("Linha", ["codigo"])


def _codigo_ou_none(ler, *args):
    try:
        return ler(*args)
    except EntradaInvalidaError:
        return None


@pytest.mark.parametrize(("valor", "_vazia", "texto"), CELULAS)
def test_rotulo_e_codigos_do_esaj_e_do_tse_leem_a_celula_do_mesmo_jeito(valor, _vazia, texto):
    esaj = _codigo_ou_none(codigo_da_linha, "codigo", valor, re.compile(r"\d+"), "cjsg")
    tse = _codigo_ou_none(normalizar_codigo_decisao, valor)

    assert rotulo_da_linha(Linha(valor), "codigo") == (texto or "(sem codigo)")
    assert esaj == tse == (texto if texto and texto.isdigit() else None)


LEITURA_DE_ESCALAR = frozenset({"isna", "notna", "isnull", "notnull", "isnan"})
"""Funções que leem uma célula solta (``pd.isna(valor)``, ``math.isnan(valor)``), com argumento.

O método da coluna (``serie.isna()``, sem argumento) não é leitura de célula
e não entra; ``float.is_integer()`` entra pela chamada sem argumento
(``pa.types.is_integer(tipo)``, com argumento, é outra coisa).
"""

LEITURAS_DE_CELULA_LIBERADAS = {
    "core/celula.py": "o próprio helper: celula_vazia e _inteiro_exato",
    "courts/tjmt/parse.py": "a data do JSON do portal, depois de pd.to_datetime (NaT), não uma célula do usuário",
    "courts/tjsp/client.py": "documento_publico da tabela que o parse do TJSP monta, não da tabela de entrada",
}


def _le_celula_a_mao(no: ast.AST) -> TypeGuard[ast.Call]:
    if not isinstance(no, ast.Call):
        return False
    nome = nome_de(no.func)
    if nome == "is_integer":
        return not no.args and isinstance(no.func, ast.Attribute)
    return nome in LEITURA_DE_ESCALAR and bool(no.args)


def test_celula_se_le_so_por_core_celula():
    """``pd.isna``, ``math.isnan`` e ``.is_integer()`` sobre um valor solto só nos módulos liberados.

    A célula da tabela de entrada (código, id ou rótulo de um DataFrame do
    usuário, que pode ter voltado de CSV ou parquet) se lê por
    ``texto_da_celula`` e ``celula_vazia``; a leitura à mão dava "nan" no
    rótulo e ``3834193.0`` no código. A AST não sabe de onde vem o valor: o
    módulo com leitura de valor solto que não é célula do usuário (parser do
    portal, tabela de saída) entra em :data:`LEITURAS_DE_CELULA_LIBERADAS`
    com o motivo. Ver ``CONTRIBUTING.md`` > **Download de PDF** > **Rótulo da linha**.
    """
    achados = [
        f"{rel}:{no.lineno}"
        for rel, arvore in arvores_do_pacote().items()
        if rel not in LEITURAS_DE_CELULA_LIBERADAS
        for no in nos_da_arvore(arvore)
        if _le_celula_a_mao(no)
    ]
    assert achados == [], "leia a célula por juscraper.core.celula (texto_da_celula, celula_vazia)"


def test_liberadas_ainda_leem_valor_solto():
    """O módulo liberado que deixou de ler valor solto sai da lista, para ela não esconder o próximo."""
    sem_uso = [
        rel for rel in LEITURAS_DE_CELULA_LIBERADAS
        if not any(_le_celula_a_mao(no) for no in nos_da_arvore(arvores_do_pacote()[rel]))
    ]
    assert sem_uso == []


@pytest.mark.parametrize(
    ("trecho", "pega"),
    [
        ("pd.isna(valor)", True),
        ("pd.notna(valor)", True),
        ("isna(valor)", True),
        ("math.isnan(valor)", True),
        ("np.isnan(valor)", True),
        ("float(valor).is_integer()", True),
        ("serie.isna()", False),
        ("tabela[coluna].notna()", False),
        ("pa.types.is_integer(tipo)", False),
    ],
)
def test_gate_da_celula_distingue_valor_solto_de_coluna(trecho, pega):
    (expressao,) = ast.parse(trecho).body
    assert _le_celula_a_mao(expressao.value) is pega
