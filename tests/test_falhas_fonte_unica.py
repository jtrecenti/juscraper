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
from tests._helpers import excecoes_do_pacote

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


def _escolhas_de_motivo(arvore: ast.Module) -> list[int]:
    """Linhas que escolhem o motivo pela exceção.

    São o ``isinstance(_, ErroDeGravacaoError)``, o ``except ErroDeGravacaoError``
    e a leitura de ``motivo`` (atributo ou ``getattr``) do nome de um
    ``except ... as <erro>`` dentro do bloco.
    """
    linhas = []
    for no in ast.walk(arvore):
        if (
            isinstance(no, ast.Call) and nome_chamado(no) == "isinstance" and len(no.args) >= 2
            and "ErroDeGravacaoError" in ast.unparse(no.args[1])
        ):
            linhas.append(no.lineno)
        if not isinstance(no, ast.ExceptHandler):
            continue
        if no.type is not None and "ErroDeGravacaoError" in ast.unparse(no.type):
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
consulta.motivo
isinstance(*par)
'''
    assert sorted(_escolhas_de_motivo(ast.parse(codigo))) == [4, 7, 9, 10]


def test_motivo_de_classe_so_em_erro_com_motivo():
    """Exceção com ``motivo`` de classe herda ``ErroComMotivo``.

    ``motivo_falha_ou_inesperada`` e os lotes leem o motivo pela base: sem
    ela, o ``motivo`` seria ignorado, e a linha sairia ``resposta_inesperada``
    ou derrubaria o lote.
    """
    sem_base = [
        f"{c.__module__}.{c.__qualname__}" for c in excecoes_do_pacote(BaseException)
        if isinstance(vars(c).get("motivo"), str) and not issubclass(c, ErroComMotivo)
    ]
    assert sem_base == []


def test_erro_com_motivo_sem_subclasse_define_o_motivo():
    """A ``ErroComMotivo`` sem subclasse é levantada e define o próprio ``motivo``; a base de família usa o da base."""
    sem_motivo = [
        f"{c.__module__}.{c.__qualname__}" for c in excecoes_do_pacote(ErroComMotivo)
        if not c.__subclasses__() and not any("motivo" in vars(k) for k in c.__mro__ if k is not ErroComMotivo)
    ]
    assert sem_motivo == []


def _getattr_de(no: ast.AST, atributo: str) -> ast.expr | None:
    """O objeto de ``getattr(<objeto>, "<atributo>", ...)``; ``None`` quando ``no`` não é essa chamada."""
    if not isinstance(no, ast.Call) or nome_chamado(no) != "getattr" or len(no.args) < 2:
        return None
    nome = no.args[1]
    return no.args[0] if isinstance(nome, ast.Constant) and nome.value == atributo else None


def _le_status_da_resposta(no: ast.AST) -> bool:
    """``<x>.response.status_code`` ou ``getattr(getattr(<x>, "response", ...), "status_code", ...)``."""
    if isinstance(no, ast.Attribute):
        return no.attr == "status_code" and isinstance(no.value, ast.Attribute) and no.value.attr == "response"
    resposta = _getattr_de(no, "status_code")
    return resposta is not None and _getattr_de(resposta, "response") is not None


_COMPARA_STATUS = (ast.Eq, ast.NotEq, ast.In, ast.NotIn)


def _status_lido_a_mao(arvore: ast.Module) -> list[int]:
    """Linhas que testam o status lido da resposta de uma exceção.

    São a comparação (``==``, ``!=``, ``in``, ``not in``) com o status e o
    ``<status> if <x>.response is not None else ...``, que o guarda numa
    variável para comparar depois (a forma do TJMG).
    """
    linhas = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Compare) and all(isinstance(op, _COMPARA_STATUS) for op in no.ops):
            if any(_le_status_da_resposta(lado) for lado in (no.left, *no.comparators)):
                linhas.append(no.lineno)
        elif isinstance(no, ast.IfExp) and _le_status_da_resposta(no.body):
            linhas.append(no.lineno)
    return linhas


def test_status_do_http_error_so_por_e_status():
    """Fora de ``core/failures.py``, o status de um ``HTTPError`` capturado se lê por ``e_status``.

    O PDPJ, o JusBR, o TJMG, o DataJud, o eSAJ e o ``e_token_invalido``
    tinham cada um o seu ``exc.response is not None and exc.response.status_code == N``.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != MOTIVO_SO_EM
        for linha in _status_lido_a_mao(arvore)
    ]
    assert fora == []


def test_gate_do_status_ve_cada_forma():
    """O gate acha o atributo, o ``getattr`` duplo, o ``in`` e o ``IfExp``, mas não o status de uma resposta direta."""
    codigo = '''
exc.response is not None and exc.response.status_code == 404
getattr(getattr(exc, "response", None), "status_code", None) != 401
exc.response.status_code in RETRYABLE_STATUSES
status = exc.response.status_code if exc.response is not None else None
resp.status_code == 403
f"HTTP {exc.response.status_code}"
'''
    assert sorted(_status_lido_a_mao(ast.parse(codigo))) == [2, 3, 4, 5]
