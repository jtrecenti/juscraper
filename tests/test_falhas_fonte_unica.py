"""Gates da fonte única das falhas: o motivo de cada exceção e as exceções capturadas por linha ou por arquivo.

Regra em ``CONTRIBUTING.md`` > **Falhas HTTP, falhas por linha e coleta
parcial** > **Falha por linha**. O motivo de uma exceção sai só de
``core/failures.py::motivo_falha_ou_inesperada``, e o ``except`` por linha ou
por arquivo nomeia uma constante, em vez de escrever a tupla à mão: as tuplas
de cada lugar já divergiram (o ``AttributeError`` de um, o ``RuntimeError`` de
outro).
"""
import ast

import pytest

from tests._ast_do_pacote import arvores_do_pacote

MODULOS_DO_EXCEPT_POR_LINHA = [
    "core/lote.py",
    "courts/_esaj/parse.py",
    "courts/_esaj/cjpg_parse.py",
    "courts/tjsp/cpopg_download.py",
    "courts/tjsp/cposg_download.py",
    "courts/tjsp/cpopg_parse.py",
    "courts/tjsp/cposg_parse.py",
    "courts/tjsp/_falhas.py",
    "courts/tjsp/_tentativas.py",
]
"""Módulos dos lotes de download e da leitura por arquivo que capturam pela constante da área.

``core/lote.py`` captura ``_FALHAS_DA_LINHA``; a leitura do eSAJ (``cjsg``,
``cjpg``, ``cpopg`` e ``cposg``), ``FALHAS_DE_LEITURA`` de ``_esaj/parse.py``;
o download do TJSP, ``FALHAS_DO_PROCESSO`` de ``tjsp/_falhas.py``.
"""

MOTIVO_SO_EM = "core/failures.py"


@pytest.mark.parametrize("modulo", MODULOS_DO_EXCEPT_POR_LINHA)
def test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao(modulo):
    """O ``except`` do lote e da leitura por arquivo nomeia uma constante, como ``FALHAS_DE_LEITURA``."""
    tuplas = [
        f"{modulo}:{no.lineno}" for no in ast.walk(arvores_do_pacote()[modulo])
        if isinstance(no, ast.ExceptHandler) and isinstance(no.type, ast.Tuple)
    ]
    assert tuplas == []


def _escolhas_de_motivo(arvore: ast.Module) -> list[int]:
    """Linhas que escolhem o motivo pela exceção: ``isinstance(_, ErroDeGravacaoError)`` e ``<erro>.motivo``.

    ``<erro>`` é o nome de um ``except ... as <erro>`` lido dentro do bloco.
    """
    linhas = []
    for no in ast.walk(arvore):
        if (
            isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "isinstance"
            and "ErroDeGravacaoError" in ast.unparse(no.args[1])
        ):
            linhas.append(no.lineno)
        if isinstance(no, ast.ExceptHandler) and no.name:
            linhas.extend(
                filho.lineno for corpo in no.body for filho in ast.walk(corpo)
                if isinstance(filho, ast.Attribute) and filho.attr == "motivo"
                and isinstance(filho.value, ast.Name) and filho.value.id == no.name
            )
    return linhas


def test_motivo_da_excecao_so_em_failures():
    """Fora de ``core/failures.py``, o lote chama ``motivo_falha_ou_inesperada`` em vez de escolher o motivo.

    O ``ErroDeGravacaoError`` e o atributo de classe ``motivo`` das exceções de
    domínio já tiveram uma cópia da regra em ``core/lote.py`` e outra em
    ``tjsp/_falhas.py``.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != MOTIVO_SO_EM
        for linha in _escolhas_de_motivo(arvore)
    ]
    assert fora == []


def test_gate_do_motivo_ve_as_duas_formas():
    """O gate acha o ``isinstance`` e o ``.motivo`` do ``except``, mas não outro ``.motivo``."""
    codigo = '''
try:
    baixar()
except Exception as erro:
    if isinstance(erro, ErroDeGravacaoError):
        pass
    motivo = erro.motivo
consulta.motivo
'''
    assert sorted(_escolhas_de_motivo(ast.parse(codigo))) == [5, 7]
