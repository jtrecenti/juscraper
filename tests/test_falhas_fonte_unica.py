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

from juscraper.core.failures import MOTIVOS_FALHA, ErroComMotivo
from tests._ast_do_pacote import Funcao, argumento_nomeado, arvores_do_pacote, nome_chamado, nomes_em, nos_da_arvore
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
    "courts/tjmg/cposg_download.py",
]
"""Módulos dos lotes de download e da leitura por arquivo que capturam pela constante da área.

``core/lote.py`` captura ``_FALHAS_DA_LINHA``; a leitura do eSAJ (``cjsg``,
``cjpg``, ``cpopg`` e ``cposg``), ``FALHAS_DE_LEITURA`` de ``_esaj/parse.py``;
o download do TJSP, ``FALHAS_DO_PROCESSO`` de ``tjsp/_falhas.py``; o ``cposg``
do TJMG, ``FALHAS_DA_CONSULTA`` de ``tjmg/cposg_download.py``.
"""

MOTIVO_SO_EM = "core/failures.py"


@pytest.mark.parametrize("modulo", MODULOS_DO_EXCEPT_POR_LINHA)
def test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao(modulo):
    """O ``except`` do lote e da leitura por arquivo nomeia uma constante, como ``FALHAS_DE_LEITURA``."""
    tuplas = [
        f"{modulo}:{no.lineno}" for no in nos_da_arvore(arvores_do_pacote()[modulo])
        if isinstance(no, ast.ExceptHandler) and isinstance(no.type, ast.Tuple)
    ]
    assert tuplas == []


def _getattr_de(no: ast.AST, atributo: str) -> ast.expr | None:
    """O objeto de ``getattr(<objeto>, "<atributo>", ...)``; ``None`` quando ``no`` não é essa chamada."""
    if not isinstance(no, ast.Call) or nome_chamado(no) != "getattr" or len(no.args) < 2:
        return None
    nome = no.args[1]
    return no.args[0] if isinstance(nome, ast.Constant) and nome.value == atributo else None


def _le_motivo(no: ast.Attribute | ast.Call, erro: str) -> bool:
    """``<erro>.motivo`` ou ``getattr(<erro>, "motivo", ...)``."""
    if isinstance(no, ast.Attribute):
        return no.attr == "motivo" and isinstance(no.value, ast.Name) and no.value.id == erro
    objeto = _getattr_de(no, "motivo")
    return isinstance(objeto, ast.Name) and objeto.id == erro


def _escolhas_de_motivo(arvore: ast.Module) -> list[int]:
    """Linhas que escolhem o motivo pela exceção.

    São o ``isinstance(_, ErroDeGravacaoError)``, o ``except ErroDeGravacaoError``
    e a leitura de ``motivo`` (atributo ou ``getattr``) do nome de um
    ``except ... as <erro>`` dentro do bloco.
    """
    linhas = []
    for no in nos_da_arvore(arvore):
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


def _le_status_da_resposta(no: ast.AST) -> bool:
    """``<x>.response.status_code`` ou ``getattr(getattr(<x>, "response", ...), "status_code", ...)``."""
    if isinstance(no, ast.Attribute):
        return no.attr == "status_code" and isinstance(no.value, ast.Attribute) and no.value.attr == "response"
    resposta = _getattr_de(no, "status_code")
    return resposta is not None and _getattr_de(resposta, "response") is not None


def _status_lido_a_mao(arvore: ast.Module) -> list[int]:
    """Linhas que leem o status da resposta de uma exceção, em vez de chamar ``status_http`` ou ``e_status``."""
    return [no.lineno for no in nos_da_arvore(arvore) if isinstance(no, ast.expr) and _le_status_da_resposta(no)]


def test_status_do_http_error_so_por_e_status():
    """Fora de ``core/failures.py``, o status de um ``HTTPError`` capturado se lê por ``e_status`` ou ``status_http``.

    O PDPJ, o JusBR, o TJMG, o DataJud, o eSAJ e o ``e_token_invalido``
    tinham cada um o seu ``exc.response is not None and exc.response.status_code == N``.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != MOTIVO_SO_EM
        for linha in _status_lido_a_mao(arvore)
    ]
    assert fora == []


def test_gate_do_status_ve_cada_forma():
    """O gate acha o atributo e o ``getattr`` duplo, mas não o status de uma resposta direta."""
    codigo = '''
exc.response is not None and exc.response.status_code == 404
status = getattr(getattr(exc, "response", None), "status_code", None)
status = exc.response.status_code if exc.response is not None else None
resp.status_code == 403
getattr(resp, "status_code", None)
'''
    assert sorted(_status_lido_a_mao(ast.parse(codigo))) == [2, 3, 4]


_TIPOS_DE_ERRO_DE_DISCO = frozenset({
    "OSError", "IOError", "EnvironmentError", "ErroDeGravacaoError",
    "PermissionError", "FileExistsError", "FileNotFoundError", "IsADirectoryError", "NotADirectoryError",
})


def _motivo_escrito_no_except_de_disco(arvore: ast.Module) -> list[int]:
    """Linhas do ``except`` que captura erro de disco e escreve o motivo, por constante ``MOTIVO_*`` ou literal."""
    linhas: list[int] = []
    for no in nos_da_arvore(arvore):
        if not (isinstance(no, ast.ExceptHandler) and no.type is not None):
            continue
        if not nomes_em(no.type) & _TIPOS_DE_ERRO_DE_DISCO:
            continue
        linhas.extend(
            filho.lineno for corpo in no.body for filho in ast.walk(corpo)
            if (isinstance(filho, ast.Name) and filho.id.startswith("MOTIVO_"))
            or (isinstance(filho, ast.Constant) and filho.value in MOTIVOS_FALHA)
        )
    return linhas


def test_erro_de_disco_sem_motivo_escrito_no_except():
    """O ``except OSError`` não escreve o motivo: o ``ErroDeGravacaoError`` sai ``erro_de_gravacao`` pela fonte única.

    As peças do ``_trf`` passavam ``MOTIVO_RESPOSTA_INESPERADA`` no ``except OSError``
    da gravação, e o disco cheio saía ``resposta_inesperada``.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items()
        for linha in _motivo_escrito_no_except_de_disco(arvore)
    ]
    assert fora == []


def test_gate_do_erro_de_disco_ve_cada_forma():
    """O gate acha a constante e o literal no ``except`` de disco (subclasse e atributo inclusos), mas não em outro."""
    codigo = '''
try:
    gravar()
except OSError:
    encerrar(MOTIVO_RESPOSTA_INESPERADA)
except (BotChallengeBlockedError, ErroDeGravacaoError):
    motivo = "resposta_inesperada"
except ValueError:
    motivo = MOTIVO_RESPOSTA_INESPERADA
except PermissionError:
    motivo = MOTIVO_RESPOSTA_INESPERADA
except download.ErroDeGravacaoError:
    motivo = MOTIVO_RESPOSTA_INESPERADA
'''
    assert sorted(_motivo_escrito_no_except_de_disco(ast.parse(codigo))) == [5, 7, 11, 13]


PECAS_SO_EM = "core/pecas.py"


_CONSTRUTORES_DA_CONSULTA = frozenset({"ConsultaComPecas", "_Consulta"})


def _encerramento_de_pecas(arvore: ast.Module) -> list[int]:
    """Linhas que encerram peças à mão.

    Função ``*encerrar_pecas`` definida, ``encerradas=`` numa chamada ou a
    consulta montada com o 5º campo (``encerradas``) posicional.
    """
    return [
        no.lineno for no in nos_da_arvore(arvore)
        if (isinstance(no, Funcao) and no.name.endswith("encerrar_pecas"))
        or (isinstance(no, ast.Call) and (
            argumento_nomeado(no, "encerradas") is not None
            or (len(no.args) >= 5 and nome_chamado(no) in _CONSTRUTORES_DA_CONSULTA)
        ))
    ]


def test_pecas_encerradas_so_por_encerrar_pecas():
    """As peças que param num bloqueio ou num erro ao gravar saem de ``core/pecas.py::encerrar_pecas``.

    O ``_trf`` e o ``_pje_api`` tinham cada um o seu ``_encerrar_pecas``, e um
    deles escolhia o motivo do erro de disco por constante.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != PECAS_SO_EM
        for linha in _encerramento_de_pecas(arvore)
    ]
    assert fora == []


def test_gate_das_pecas_encerradas_ve_cada_forma():
    """O gate acha a função e o ``encerradas=``, nomeado ou posicional, mas não a chamada do helper."""
    codigo = '''
def _encerrar_pecas(consulta):
    return consulta._replace(encerradas=2)
_Consulta(html, motivo, [], [], encerradas=1)
encerrar_pecas(parcial, ids, exc, rotulo="TRF5, processo 1", logger=logger)
async def encerrar_pecas(consulta): ...
pecas.ConsultaComPecas(html, motivo, [], falhas, len(extras))
_Consulta(html, None, paths, falhas)
'''
    assert sorted(_encerramento_de_pecas(ast.parse(codigo))) == [2, 3, 4, 6, 7]


COLUNAS_SO_EM = "core/failures.py"


def _colunas_preenchidas_a_mao(arvore: ast.Module) -> list[int]:
    """Linhas de ``{**dict.fromkeys(...), ...}``, a linha preenchida sem ``linha_com_colunas``."""
    return [
        no.lineno for no in nos_da_arvore(arvore) if isinstance(no, ast.Dict)
        and any(
            chave is None and isinstance(valor, ast.Call) and ast.unparse(valor.func) == "dict.fromkeys"
            for chave, valor in zip(no.keys, no.values, strict=True)
        )
    ]


def test_linha_nao_lida_preenchida_so_por_linha_com_colunas():
    """As colunas que faltam na linha não lida vêm de ``core/failures.py::linha_com_colunas``.

    O ``_trf``, o ``_pje_api``, o TRF6 e o PDPJ tinham cada um a sua cópia.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != COLUNAS_SO_EM
        for linha in _colunas_preenchidas_a_mao(arvore)
    ]
    assert fora == []


def test_gate_das_colunas_ve_cada_forma():
    """O gate acha o desempacotamento de ``dict.fromkeys``, mas não o ``dict.fromkeys`` solto."""
    codigo = '''
linha = {**dict.fromkeys(COLUNAS_DETALHE), **row}
linha = {"id_cnj": cnj, **dict.fromkeys(COLUNAS)}
ordem = list(dict.fromkeys(colunas))
'''
    assert sorted(_colunas_preenchidas_a_mao(ast.parse(codigo))) == [2, 3]


def _anotada_como_excecao(anotacao: ast.expr | None) -> bool:
    """A anotação cita ``Exception``, ``BaseException`` ou uma classe ``...Error``."""
    return anotacao is not None and any(
        isinstance(no, ast.Name) and (no.id in {"Exception", "BaseException"} or no.id.endswith("Error"))
        for no in ast.walk(anotacao)
    )


_NOMES_DE_EXCECAO = frozenset({"exc", "erro", "err", "error", "excecao"})
"""Nomes que o pacote dá à exceção desempacotada num laço, como ``for i, f, exc in falhas``."""


def _alvos_de_laco(funcao: ast.AST) -> set[str]:
    """Os nomes de :data:`_NOMES_DE_EXCECAO` (ou ``erro_*``) nos alvos de ``for`` e de compreensão."""
    alvos = [no.target for no in ast.walk(funcao) if isinstance(no, ast.For | ast.AsyncFor | ast.comprehension)]
    return {
        no.id for alvo in alvos for no in ast.walk(alvo)
        if isinstance(no, ast.Name) and (no.id in _NOMES_DE_EXCECAO or no.id.startswith("erro_"))
    }


def _excecoes_por_repr(arvore: ast.Module) -> list[int]:
    """Linhas que descrevem uma exceção por ``{<erro>!r}`` ou ``repr(<erro>)``, sem as notas.

    A exceção é o nome de um ``except ... as <erro>`` da função (ou de uma que
    a contém), um parâmetro anotado como exceção ou o nome de exceção
    desempacotado num laço (:func:`_alvos_de_laco`).
    """
    linhas = set()
    for funcao in ast.walk(arvore):
        if not isinstance(funcao, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        argumentos = [*funcao.args.posonlyargs, *funcao.args.args, *funcao.args.kwonlyargs]
        excecoes = {arg.arg for arg in argumentos if _anotada_como_excecao(arg.annotation)}
        excecoes |= {no.name for no in ast.walk(funcao) if isinstance(no, ast.ExceptHandler) and no.name}
        excecoes |= _alvos_de_laco(funcao)
        for no in ast.walk(funcao):
            if isinstance(no, ast.FormattedValue) and no.conversion == ord("r"):
                valor = no.value
            elif nome_chamado(no) == "repr" and isinstance(no, ast.Call) and no.args:
                valor = no.args[0]
            else:
                continue
            if isinstance(valor, ast.Name) and valor.id in excecoes:
                linhas.add(no.lineno)
    return sorted(linhas)


def test_excecao_na_mensagem_so_por_descrever_erro():
    """Fora de ``core/failures.py``, a mensagem que cita uma exceção a descreve por ``descrever_erro``.

    ``{exc!r}`` não mostra as notas do erro, e elas trazem a pasta que ficou
    com os arquivos baixados ou as falhas anteriores ao 401. O ``ColetaParcialError``
    do laço de páginas, da divisão por data, do PDPJ e do TJPE as perdia.
    """
    fora = [
        f"{modulo}:{linha}" for modulo, arvore in arvores_do_pacote().items() if modulo != MOTIVO_SO_EM
        for linha in _excecoes_por_repr(arvore)
    ]
    assert fora == []


def test_gate_do_repr_ve_cada_forma():
    """O gate acha o ``!r`` e o ``repr`` do erro capturado e do parâmetro de exceção, mas não de outro valor."""
    codigo = '''
def mensagem(pagina: int, exc: Exception, causa: BaseException | None) -> str:
    return f"{pagina!r} {exc!r} {causa!r}"

def baixar(valor):
    try:
        pedir(valor)
    except ValueError as erro:
        def dizer():
            return f"{erro!r}"
        raise RuntimeError(repr(erro) + repr(valor) + f"{valor!r} {erro}")

def resumir(falhas):
    textos = [f"{i} a {f}: {exc!r}" for i, f, exc in falhas]
    for pagina, erro_da_pagina in falhas:
        textos.append(f"{pagina!r}: {erro_da_pagina!r}")
'''
    assert _excecoes_por_repr(ast.parse(codigo)) == [3, 10, 11, 14, 16]
