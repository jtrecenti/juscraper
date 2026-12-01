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

from juscraper.core.failures import ErroComMotivo
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado
from tests._helpers import subclasses
from tests.schemas._registro import modulos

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

ESCOLHEM_O_MOTIVO = ("ErroDeGravacaoError", "ErroComMotivo")
"""Classes cujo ``isinstance`` ou ``except`` fora de ``core/failures.py`` seria uma cópia da escolha do motivo."""


@pytest.mark.parametrize("modulo", MODULOS_DO_EXCEPT_POR_LINHA)
def test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao(modulo):
    """O ``except`` do lote e da leitura por arquivo nomeia uma constante, como ``FALHAS_DE_LEITURA``."""
    tuplas = [
        f"{modulo}:{no.lineno}" for no in ast.walk(arvores_do_pacote()[modulo])
        if isinstance(no, ast.ExceptHandler) and isinstance(no.type, ast.Tuple)
    ]
    assert tuplas == []


def _le_motivo(no: ast.Attribute | ast.Call, erro: str) -> bool:
    """``<erro>.motivo`` ou ``getattr(<erro>, "motivo", ...)``."""
    if isinstance(no, ast.Attribute):
        return no.attr == "motivo" and isinstance(no.value, ast.Name) and no.value.id == erro
    if nome_chamado(no) != "getattr" or len(args := no.args) < 2:
        return False
    return (
        isinstance(args[0], ast.Name) and args[0].id == erro
        and isinstance(args[1], ast.Constant) and args[1].value == "motivo"
    )


def _nomeia_quem_escolhe(no: ast.expr) -> bool:
    texto = ast.unparse(no)
    return any(nome in texto for nome in ESCOLHEM_O_MOTIVO)


def _escolhas_de_motivo(arvore: ast.Module) -> list[int]:
    """Linhas que escolhem o motivo pela exceção.

    São o ``isinstance`` e o ``except`` de :data:`ESCOLHEM_O_MOTIVO` e a leitura de
    ``motivo`` (atributo ou ``getattr``) do nome de um ``except ... as <erro>``
    dentro do bloco.
    """
    linhas = []
    for no in ast.walk(arvore):
        if (
            isinstance(no, ast.Call) and nome_chamado(no) == "isinstance" and len(no.args) >= 2
            and _nomeia_quem_escolhe(no.args[1])
        ):
            linhas.append(no.lineno)
        if not isinstance(no, ast.ExceptHandler):
            continue
        if no.type is not None and _nomeia_quem_escolhe(no.type):
            linhas.append(no.lineno)
        if no.name:
            linhas.extend(
                filho.lineno for corpo in no.body for filho in ast.walk(corpo)
                if isinstance(filho, ast.Attribute | ast.Call) and _le_motivo(filho, no.name)
            )
    return linhas


def test_motivo_da_excecao_so_em_failures():
    """Fora de ``core/failures.py``, o lote chama ``motivo_falha_ou_inesperada`` em vez de escolher o motivo.

    O ``ErroDeGravacaoError`` e o ``motivo`` da ``ErroComMotivo`` já tiveram uma cópia da regra em
    ``core/lote.py`` e outra em ``tjsp/_falhas.py``.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != MOTIVO_SO_EM
        for linha in _escolhas_de_motivo(arvore)
    ]
    assert fora == []


def test_gate_do_motivo_ve_cada_forma():
    """O gate acha o ``isinstance``, o ``except`` e o ``motivo`` do erro capturado, mas não outro ``.motivo``."""
    codigo = '''
try:
    baixar()
except ErroDeGravacaoError:
    pass
except Exception as erro:
    if isinstance(erro, ErroDeGravacaoError):
        pass
    motivo = erro.motivo
    motivo = getattr(erro, "motivo", None)
    if isinstance(erro, ErroComMotivo):
        pass
consulta.motivo
isinstance(*par)
'''
    assert sorted(_escolhas_de_motivo(ast.parse(codigo))) == [4, 7, 9, 10, 11]


def _excecoes_do_pacote() -> list[type]:
    list(modulos())  # importa o pacote inteiro, para ``subclasses`` ver todas as exceções
    return [classe for classe in subclasses(BaseException) if classe.__module__.startswith("juscraper.")]


def test_motivo_de_classe_so_em_erro_com_motivo():
    """Exceção com ``motivo`` de classe herda ``ErroComMotivo``.

    ``motivo_falha_ou_inesperada`` e os lotes leem o motivo pela base: sem
    ela, o ``motivo`` seria ignorado, e a linha sairia ``resposta_inesperada``
    ou derrubaria o lote.
    """
    sem_base = [
        f"{c.__module__}.{c.__qualname__}" for c in _excecoes_do_pacote()
        if isinstance(vars(c).get("motivo"), str) and not issubclass(c, ErroComMotivo)
    ]
    assert sem_base == []


def test_erro_com_motivo_sem_subclasse_define_o_motivo():
    """A ``ErroComMotivo`` sem subclasse é levantada e define o próprio ``motivo``; a base de família usa o da base."""
    sem_motivo = [
        f"{c.__module__}.{c.__qualname__}" for c in _excecoes_do_pacote()
        if issubclass(c, ErroComMotivo) and not c.__subclasses__()
        and not any("motivo" in vars(k) for k in c.__mro__ if k is not ErroComMotivo)
    ]
    assert sem_motivo == []
