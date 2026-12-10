"""Gates da fonte única das falhas: o motivo de cada exceção e as exceções capturadas por linha ou por arquivo.

Regra em ``CONTRIBUTING.md`` > **Falhas HTTP, falhas por linha e coleta
parcial** > **Falha por linha**. O motivo de uma exceção sai só de
``core/failures.py::motivo_falha_ou_inesperada``, e o ``except`` por linha ou
por arquivo nomeia uma constante, em vez de escrever a tupla à mão: as tuplas
de cada lugar já divergiram (o ``AttributeError`` de um, o ``RuntimeError`` de
outro).
"""
import ast
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from juscraper.core.failures import MOTIVOS_FALHA, ErroComMotivo
from tests._ast_do_pacote import (
    MODULO,
    Funcao,
    argumento_nomeado,
    arvores_do_pacote,
    nome_chamado,
    nome_de,
    nomes_em,
    nos_da_arvore,
)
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
    """A anotação cita ``Exception``, ``BaseException`` ou uma classe ``...Error`` (também ``requests.HTTPError``)."""
    return anotacao is not None and any(
        nome in {"Exception", "BaseException"} or nome.endswith("Error") for nome in nomes_em(anotacao)
    )


_NOMES_DE_EXCECAO = frozenset({"exc", "erro", "err", "error", "excecao"})
"""Nomes que o pacote dá à exceção desempacotada num laço, como ``for i, f, exc in falhas``."""


def _nome_de_excecao(nome: str) -> bool:
    return nome in _NOMES_DE_EXCECAO or nome.startswith("erro_")


def _destinos_da_chamada(chamada: ast.Call) -> list[ast.expr]:
    """O texto que a chamada leva a quem usa a biblioteca: a mensagem de um ``ColetaParcialError``, uma nota, um resumo.

    O primeiro argumento de ``ColetaParcialError(...)`` (ou ``mensagem=``), o de
    ``<erro>.add_note(...)`` e as entradas de ``resumir_falhas(...)`` (ou ``falhas=``).
    """
    nome = nome_chamado(chamada)
    if nome == "add_note" and isinstance(chamada.func, ast.Attribute):
        return chamada.args[:1]
    por_nome = {"ColetaParcialError": "mensagem", "resumir_falhas": "falhas"}.get(nome or "")
    if por_nome is None:
        return []
    nomeado = argumento_nomeado(chamada, por_nome)
    return [*chamada.args[:1], *([nomeado] if nomeado is not None else [])]


@dataclass(frozen=True)
class _Escopo:
    """Onde está um nó: o módulo, as funções que o contêm (a mais interna por último) e a classe do método."""

    modulo: str
    funcoes: tuple[Funcao, ...]
    classe: ast.ClassDef | None


_Origens = list[tuple[ast.expr, _Escopo]]

_METODOS_DE_TEXTO = frozenset({
    "capitalize", "format", "join", "lower", "lstrip", "removeprefix", "removesuffix", "replace", "rstrip", "strip",
    "upper",
})
"""Métodos de ``str`` que levam o texto do objeto adiante (``f"... {exc}".rstrip(".")``)."""


def _sem_aninhadas(funcao: ast.AST) -> Iterator[ast.AST]:
    """Os nós do corpo de ``funcao``, sem entrar nas funções, lambdas e classes de dentro dele."""
    pendentes = list(ast.iter_child_nodes(funcao))
    while pendentes:
        no = pendentes.pop()
        yield no
        if not isinstance(no, Funcao | ast.Lambda | ast.ClassDef):
            pendentes.extend(ast.iter_child_nodes(no))


def _parametros(funcao: Funcao) -> list[ast.arg]:
    argumentos = funcao.args
    return [*argumentos.posonlyargs, *argumentos.args, *argumentos.kwonlyargs]


def _cria_excecao(valor: ast.expr | None) -> bool:
    """``RuntimeError(...)``, ``Exception(...)``: o valor é uma exceção nova."""
    nome = nome_chamado(valor) if valor is not None else None
    return nome is not None and (nome.endswith("Error") or nome in {"Exception", "BaseException"})


def _campos(classe: ast.ClassDef) -> list[str] | None:
    """Os campos da ``@dataclass`` ou da ``NamedTuple``, na ordem do construtor; ``None`` para outra classe."""
    decoradores = {nome_de(d.func if isinstance(d, ast.Call) else d) for d in classe.decorator_list}
    if "dataclass" not in decoradores and "NamedTuple" not in {nome_de(base) for base in classe.bases}:
        return None
    return [no.target.id for no in classe.body if isinstance(no, ast.AnnAssign) and isinstance(no.target, ast.Name)]


def _pares(alvo: ast.expr, valor: ast.expr) -> Iterator[tuple[str, ast.expr]]:
    """``(nome, valor)`` de cada nome de ``alvo``; a tupla que recebe outra do mesmo tamanho, elemento a elemento."""
    sequencias = ast.Tuple | ast.List
    if isinstance(alvo, sequencias) and isinstance(valor, sequencias) and len(alvo.elts) == len(valor.elts):
        for parte, valor_da_parte in zip(alvo.elts, valor.elts, strict=True):
            yield from _pares(parte, valor_da_parte)
        return
    yield from ((nome.id, valor) for nome in ast.walk(alvo) if isinstance(nome, ast.Name))


def _ligacoes_do_no(no: ast.AST) -> Iterator[tuple[str, ast.expr]]:
    """``(nome, valor)`` que ``no`` liga: atribuição, ``for``, ``with ... as``, ``:=`` e ``<lista>.append``."""
    if isinstance(no, ast.Assign):
        for alvo in no.targets:
            yield from _pares(alvo, no.value)
    elif isinstance(no, ast.AugAssign | ast.AnnAssign | ast.NamedExpr) and no.value is not None:
        yield from _pares(no.target, no.value)
    elif isinstance(no, ast.For | ast.AsyncFor):
        yield from _pares(no.target, no.iter)
    elif isinstance(no, ast.withitem) and no.optional_vars is not None:
        yield from _pares(no.optional_vars, no.context_expr)
    elif (
        isinstance(no, ast.Call) and nome_chamado(no) in {"append", "extend"} and no.args
        and isinstance(no.func, ast.Attribute) and isinstance(no.func.value, ast.Name)
    ):
        yield no.func.value.id, no.args[0]


class _FluxoDasMensagens:
    """O que chega aos destinos de :func:`_destinos_da_chamada`, seguido pelo pacote inteiro.

    A partir de cada destino, segue o nome até o valor ligado a ele, o parâmetro
    até o argumento de cada chamada da função (pelo nome dela, também por
    ``partial``; o do ``__init__``, até o argumento de ``Classe(...)``), a função
    chamada ou citada até o ``return`` dela, o campo de ``@dataclass`` ou
    ``NamedTuple`` até o argumento do construtor e o ``self.<atributo>`` até o
    valor guardado nele. Da chamada de fora do pacote (``" ".join(...)``,
    ``filter``, ``<texto>.rstrip(".")``), segue os argumentos e o objeto do
    método. O parâmetro que é a própria exceção não é seguido: ele não leva
    texto.
    """

    def __init__(self, arvores: dict[str, ast.Module]) -> None:
        self.escopo_de: dict[int, _Escopo] = {}
        self.do_modulo: dict[str, list[Funcao]] = defaultdict(list)
        self.chamadas: dict[str, list[tuple[ast.Call, _Escopo]]] = defaultdict(list)
        self.campos: dict[str, list[str]] = {}
        self.metodos: dict[tuple[str, str], list[Funcao]] = defaultdict(list)
        self.guardados: dict[tuple[str, str], _Origens] = defaultdict(list)
        self.destinos: _Origens = []
        self._excecoes: dict[int, frozenset[str]] = {}
        self._ligacoes: dict[int, dict[str, list[ast.expr]]] = {}
        self._retornos: dict[int, list[ast.expr]] = {}
        for modulo, arvore in arvores.items():
            self._indexar(arvore, _Escopo(modulo, (), None))

    def _indexar(self, no: ast.AST, escopo: _Escopo) -> None:
        for filho in ast.iter_child_nodes(no):
            filho_escopo = escopo
            if isinstance(filho, Funcao):
                filho_escopo = _Escopo(escopo.modulo, (*escopo.funcoes, filho), escopo.classe)
                self.escopo_de[id(filho)] = filho_escopo
                if not escopo.funcoes and escopo.classe is None:
                    self.do_modulo[filho.name].append(filho)
                elif not escopo.funcoes and escopo.classe is not None:
                    self.metodos[(escopo.classe.name, filho.name)].append(filho)
            elif isinstance(filho, ast.ClassDef):
                filho_escopo = _Escopo(escopo.modulo, escopo.funcoes, filho)
                if (campos := _campos(filho)) is not None:
                    self.campos[filho.name] = campos
            elif isinstance(filho, ast.Assign | ast.AnnAssign) and filho.value is not None:
                self._guardar_em_self(filho, escopo)
            elif isinstance(filho, ast.Call):
                self.destinos += [(destino, escopo) for destino in _destinos_da_chamada(filho)]
                nome = nome_chamado(filho)
                if nome == "partial" and filho.args:
                    nome = nome_de(filho.args[0])
                if nome is not None:
                    self.chamadas[nome].append((filho, escopo))
            self._indexar(filho, filho_escopo)

    def _guardar_em_self(self, atribuicao: ast.Assign | ast.AnnAssign, escopo: _Escopo) -> None:
        """Guarda o valor de ``self.<atributo> = ...`` no corpo de um método, para ``origens_de_self``."""
        if escopo.classe is None or len(escopo.funcoes) != 1 or atribuicao.value is None:
            return
        alvos = atribuicao.targets if isinstance(atribuicao, ast.Assign) else [atribuicao.target]
        for alvo in alvos:
            if isinstance(alvo, ast.Attribute) and nome_de(alvo.value) == "self":
                self.guardados[(escopo.classe.name, alvo.attr)].append((atribuicao.value, escopo))

    def excecoes(self, funcao: Funcao) -> frozenset[str]:
        """Os nomes que são exceção em ``funcao``: ``except ... as``, parâmetro anotado ou desempacotado num laço.

        Também contam o parâmetro de ``lambda`` com nome de exceção (``lambda
        exc: ...``) e a variável anotada como exceção ou ligada a uma nova
        (``causa = RuntimeError(...)``).
        """
        if id(funcao) not in self._excecoes:
            nomes = {arg.arg for arg in _parametros(funcao) if _anotada_como_excecao(arg.annotation)}
            for no in ast.walk(funcao):
                if isinstance(no, ast.ExceptHandler) and no.name:
                    nomes.add(no.name)
                elif isinstance(no, ast.Assign) and _cria_excecao(no.value):
                    nomes |= {alvo.id for alvo in no.targets if isinstance(alvo, ast.Name)}
                elif isinstance(no, ast.AnnAssign) and isinstance(no.target, ast.Name) and (
                    _anotada_como_excecao(no.annotation) or _cria_excecao(no.value)
                ):
                    nomes.add(no.target.id)
                elif isinstance(no, ast.For | ast.AsyncFor | ast.comprehension):
                    nomes |= {alvo.id for alvo in ast.walk(no.target)
                              if isinstance(alvo, ast.Name) and _nome_de_excecao(alvo.id)}
                elif isinstance(no, ast.Lambda):
                    nomes |= {arg.arg for arg in no.args.args if _nome_de_excecao(arg.arg)}
            self._excecoes[id(funcao)] = frozenset(nomes)
        return self._excecoes[id(funcao)]

    def ligacoes(self, funcao: Funcao) -> dict[str, list[ast.expr]]:
        """O valor de cada nome ligado no corpo de ``funcao`` (:func:`_ligacoes_do_no`) e o ``return`` da aninhada."""
        if id(funcao) not in self._ligacoes:
            ligacoes: dict[str, list[ast.expr]] = defaultdict(list)
            for no in _sem_aninhadas(funcao):
                if isinstance(no, Funcao):
                    ligacoes[no.name] += self.retornos(no)
                for nome, valor in _ligacoes_do_no(no):
                    ligacoes[nome].append(valor)
            self._ligacoes[id(funcao)] = ligacoes
        return self._ligacoes[id(funcao)]

    def retornos(self, funcao: Funcao) -> list[ast.expr]:
        if id(funcao) not in self._retornos:
            self._retornos[id(funcao)] = [
                no.value for no in _sem_aninhadas(funcao) if isinstance(no, ast.Return) and no.value is not None
            ]
        return self._retornos[id(funcao)]

    def _do_corpo(self, funcoes: list[Funcao]) -> _Origens:
        """Os ``return`` de cada função, no escopo do corpo dela."""
        return [(valor, self.escopo_de[id(funcao)]) for funcao in funcoes for valor in self.retornos(funcao)]

    def _argumentos(self, nome: str, posicao: int, param: str, *, metodo: bool) -> _Origens:
        """O argumento de ``param`` em cada chamada de ``nome``, por posição ou por nome, também por ``partial``."""
        achados = []
        for chamada, escopo in self.chamadas.get(nome, []):
            por_partial = nome_chamado(chamada) == "partial"
            alvo = chamada.args[0] if por_partial else chamada.func
            posicionais = chamada.args[1:] if por_partial else chamada.args
            indice = posicao - int(metodo and isinstance(alvo, ast.Attribute))
            nomeado = argumento_nomeado(chamada, param)
            if nomeado is not None:
                achados.append((nomeado, escopo))
            elif 0 <= indice < len(posicionais) and not any(isinstance(a, ast.Starred) for a in posicionais[:indice]):
                achados.append((posicionais[indice], escopo))
        return achados

    def origens_do_nome(self, nome: str, escopo: _Escopo) -> _Origens | None:
        """De onde vem o valor de ``nome`` lido em ``escopo``; ``None`` quando não é do pacote (``len``, ``str``)."""
        for funcao in reversed(escopo.funcoes):
            parametros = [arg.arg for arg in _parametros(funcao)]
            if nome in parametros:
                if nome in self.excecoes(funcao):
                    return []
                if funcao.name == "__init__" and escopo.classe is not None and funcao is escopo.funcoes[0]:
                    # ``Classe(...)`` não passa o ``self``.
                    return self._argumentos(escopo.classe.name, parametros.index(nome) - 1, nome, metodo=False)
                metodo = parametros[0] in {"self", "cls"}
                return self._argumentos(funcao.name, parametros.index(nome), nome, metodo=metodo)
            if valores := self.ligacoes(funcao).get(nome):
                return [(valor, self.escopo_de[id(funcao)]) for valor in valores]
        funcoes = self.do_modulo.get(nome, [])
        do_mesmo_modulo = [funcao for funcao in funcoes if self.escopo_de[id(funcao)].modulo == escopo.modulo]
        return self._do_corpo(do_mesmo_modulo or funcoes) if funcoes else None

    def origens_de_self(self, atributo: str, escopo: _Escopo) -> _Origens | None:
        """``self.<atributo>`` num método: o ``return`` do método, o argumento do campo ou o valor guardado.

        O valor guardado é o de ``self.<atributo> = ...`` num método da classe;
        o argumento do campo, o do construtor da ``@dataclass`` ou ``NamedTuple``.
        ``None`` fora de método ou quando a classe não tem o atributo.
        """
        classe = escopo.classe
        if classe is None:
            return None
        if metodos := self.metodos.get((classe.name, atributo)):
            return self._do_corpo(metodos)
        atribuidos = self.guardados.get((classe.name, atributo), [])
        campos = self.campos.get(classe.name, [])
        if atributo not in campos:
            return atribuidos or None
        return [*atribuidos, *self._argumentos(classe.name, campos.index(atributo), atributo, metodo=False)]

    def _origens_da_chamada(self, chamada: ast.Call, escopo: _Escopo) -> tuple[_Origens, list[ast.expr]]:
        """As origens do valor da chamada e os nós dela a percorrer ainda.

        Da função do pacote (o nome ligado no escopo, a função do módulo ou
        importada, ``self.<método>``), o ``return``, e os argumentos entram pelo
        parâmetro. De ``partial``, a função. De ``"...".join``, ``"...".format``,
        ``filter``, ``list``, ``tuple`` e ``sorted``, os argumentos; dos métodos de
        ``str`` (:data:`_METODOS_DE_TEXTO`), o objeto e os argumentos. As demais
        chamadas não levam o texto adiante.
        """
        funcao = chamada.func
        nome = nome_chamado(chamada)
        if nome == "partial" and chamada.args:
            return [], chamada.args[:1]
        argumentos = [*chamada.args, *(kw.value for kw in chamada.keywords)]
        if isinstance(funcao, ast.Attribute) and nome_de(funcao.value) != "self":
            return [], [funcao.value, *argumentos] if nome in _METODOS_DE_TEXTO else []
        if isinstance(funcao, ast.Attribute):
            return self.origens_de_self(funcao.attr, escopo) or [], []
        if isinstance(funcao, ast.Name):
            origens = self.origens_do_nome(funcao.id, escopo)
            if origens is not None:
                return origens, []
            return [], argumentos if funcao.id in {"filter", "list", "tuple", "sorted"} else []
        return [], []

    def _percorrer(self, expressao: ast.expr, escopo: _Escopo, achados: set[tuple[str, int]]) -> _Origens:
        """Confere ``expressao`` e devolve as origens a seguir dela."""
        excecoes = frozenset().union(*(self.excecoes(funcao) for funcao in escopo.funcoes))
        funcao = escopo.funcoes[-1].name if escopo.funcoes else MODULO
        conferir = escopo.modulo != MOTIVO_SO_EM and (escopo.modulo, funcao) not in TEXTO_COM_FORMATO_PROPRIO
        origens: _Origens = []
        pendentes: list[ast.AST] = [expressao]
        while pendentes:
            no = pendentes.pop()
            if conferir and _formata_excecao(no, excecoes):
                achados.add((escopo.modulo, getattr(no, "lineno", 0)))
            if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Load):
                origens += self.origens_do_nome(no.id, escopo) or []
            elif isinstance(no, ast.Call):
                da_chamada, resto = self._origens_da_chamada(no, escopo)
                origens += da_chamada
                pendentes += resto
            elif isinstance(no, ast.Attribute):
                if nome_de(no.value) == "self":
                    origens += self.origens_de_self(no.attr, escopo) or []
            elif isinstance(no, ast.Lambda):
                pendentes.append(no.body)
            elif isinstance(no, ast.ListComp | ast.SetComp | ast.GeneratorExp):
                pendentes += [no.elt, *(gerador.iter for gerador in no.generators)]
            elif isinstance(no, ast.Subscript):
                pendentes.append(no.value)
            else:
                pendentes.extend(ast.iter_child_nodes(no))
        return origens

    def excecoes_formatadas(self) -> list[str]:
        """``modulo:linha`` de cada exceção formatada à mão no texto de um destino, fora de ``core/failures.py``."""
        fila = list(self.destinos)
        vistos: set[int] = set()
        achados: set[tuple[str, int]] = set()
        while fila:
            expressao, escopo = fila.pop()
            if id(expressao) not in vistos:
                vistos.add(id(expressao))
                fila += self._percorrer(expressao, escopo, achados)
        return [f"{modulo}:{linha}" for modulo, linha in sorted(achados)]


def _formata_excecao(no: ast.AST, excecoes: frozenset[str]) -> bool:
    """``{exc}`` (com ou sem conversão), ``str``, ``repr`` ou ``format`` dela, ``"...".format(exc)`` ou ``% exc``."""

    def e_excecao(valor: ast.AST) -> bool:
        return isinstance(valor, ast.Name) and valor.id in excecoes

    if isinstance(no, ast.FormattedValue):
        return e_excecao(no.value)
    if isinstance(no, ast.Call) and (
        nome_chamado(no) == "format" or (isinstance(no.func, ast.Name) and no.func.id in {"str", "repr"})
    ):
        return any(e_excecao(valor) for valor in [*no.args, *(kw.value for kw in no.keywords)])
    if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Mod) and isinstance(no.left, ast.Constant):
        return any(e_excecao(valor) for valor in (no.right.elts if isinstance(no.right, ast.Tuple) else [no.right]))
    return False


TEXTO_COM_FORMATO_PROPRIO = {
    ("aggregators/datajud/client.py", "_linha_de_falha"): (
        "a coluna error de contar_processos, que a nota do 401 repete: o formato '<Classe>: <msg>' da exceção sem "
        "motivo está documentado no CHANGELOG (#489)"
    ),
}
"""Funções cujo texto chega a um destino com a exceção formatada de propósito, com o motivo."""


def test_excecao_no_texto_da_coleta_so_por_descrever_erro():
    """Fora de ``core/failures.py``, o texto que chega a um destino descreve a exceção por ``descrever_erro``.

    Destino é a mensagem de um ``ColetaParcialError``, uma nota ou uma entrada
    de ``resumir_falhas``; ``texto_do_erro`` serve para repetir outro
    ``ColetaParcialError``. ``{exc!r}``, ``{exc}`` e ``str(exc)`` não mostram as notas do erro, e elas
    trazem a pasta que ficou com os arquivos baixados ou as falhas anteriores
    ao 401. O gate segue o texto desde o destino; o ``ValueError`` de entrada
    inválida, que não chega a nenhum deles, pode citar ``{exc}``.
    """
    assert _FluxoDasMensagens(arvores_do_pacote()).excecoes_formatadas() == []


@pytest.mark.parametrize(("modulo", "funcao"), sorted(TEXTO_COM_FORMATO_PROPRIO))
def test_formato_proprio_existe(modulo, funcao):
    """A função isenta do gate continua no módulo: a isenção de uma função removida esconderia outra de mesmo nome."""
    assert (modulo, funcao) in {
        (modulo, no.name) for no in nos_da_arvore(arvores_do_pacote()[modulo]) if isinstance(no, Funcao)
    }


def test_gate_do_texto_da_coleta_ve_cada_forma():
    """O gate segue o texto pela variável, pela função, pelo parâmetro, por ``partial`` e pelo campo da dataclass.

    Segue também o atributo guardado no ``__init__`` e o método de ``str`` (``f"...".rstrip(".")``).
    """
    codigo = '''
def descrever(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"

def sufixo(exc: Exception) -> str:
    return " Causa: " + descrever(exc)

def falhar(mensagem: str, causa: Exception):
    raise ColetaParcialError(mensagem, resultado=None, falhas=[(None, None, causa)])

def texto_padrao(paginas, exc: Exception) -> str:
    return "faltam %s (%s)" % (paginas, exc)

@dataclass
class Parcial:
    mensagem: Callable[[Exception], str]

    def levantar(self, exc: Exception):
        falhar(self.mensagem(exc), exc)

def baixar(valor, mensagem=None):
    try:
        pedir(valor)
    except OSError as erro:
        falhar("parou." + sufixo(erro), erro)
        Parcial(mensagem or partial(texto_padrao, [2])).levantar(erro)
        texto = f"lido {valor!r}"
        texto += " ({}).".format(erro)
        erro.add_note(texto)
        raise ValueError(f"entrada inválida: {erro}") from erro

def avisar(falhas):
    resumir_falhas([f"{i}: {str(exc)}" for i, exc in falhas], "páginas")

def baixar_outro():
    baixar(1, mensagem=lambda exc: f"outro ({exc!r})")

class Guarda:
    def __init__(self, texto):
        self.texto = texto

    def levantar(self):
        raise ColetaParcialError(self.texto, resultado=None, falhas=[])

def terceiro():
    try:
        pedir()
    except OSError as erro:
        erro.add_note(f"falhou: {erro}".rstrip("."))
        Guarda(f"guardado ({erro})").levantar()

def criada_aqui():
    causa = RuntimeError("página curta")
    falhar(f"parou: {causa}", causa)
'''
    achados = _FluxoDasMensagens({"m.py": ast.parse(codigo)}).excecoes_formatadas()
    assert achados == ["m.py:3", "m.py:12", "m.py:28", "m.py:33", "m.py:36", "m.py:49", "m.py:50", "m.py:54"]


def _notas_lidas_a_mao(arvore: ast.Module) -> list[int]:
    """Linhas com ``getattr(<erro>, "__notes__", ...)``, que refaz ``notas_do_erro``."""
    return sorted(
        no.lineno for no in ast.walk(arvore)
        if isinstance(no, ast.Call) and nome_chamado(no) == "getattr" and len(no.args) >= 2
        and isinstance(no.args[1], ast.Constant) and no.args[1].value == "__notes__"
    )


def test_testes_leem_as_notas_por_notas_do_erro():
    """As notas de um erro, nos testes, saem de ``juscraper.core.failures.notas_do_erro``.

    O ``getattr(erro, "__notes__", [])`` refaz o helper e não converte a nota
    que não é ``str``, que o traceback aceita.
    """
    raiz = Path(__file__).parent
    textos = {arquivo: arquivo.read_text(encoding="utf-8") for arquivo in sorted(raiz.rglob("*.py"))}
    fora = [
        f"{arquivo.relative_to(raiz)}:{linha}" for arquivo, texto in textos.items() if "__notes__" in texto
        for linha in _notas_lidas_a_mao(ast.parse(texto))
    ]
    assert fora == []


def test_gate_das_notas_ve_cada_forma():
    codigo = '''
notas = " ".join(getattr(erro, "__notes__", []))
assert not getattr(erro.value, "__notes__", None)
nome = getattr(erro, "__name__", None)
'''
    assert _notas_lidas_a_mao(ast.parse(codigo)) == [2, 3]
