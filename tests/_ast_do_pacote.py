"""Andaime dos testes estruturais que leem o código de ``src/juscraper`` pela AST.

Os testes que varrem o pacote precisam das mesmas duas coisas: os arquivos do
pacote, com o caminho relativo que vai na mensagem, e cada nó com o nome
qualificado do escopo em que está. A leitura do pacote (:func:`arvores_do_pacote`),
os nós de cada módulo (:func:`nos_da_arvore` e :func:`nos_com_escopo`, caminhados
uma vez por processo), os nomes lidos de ``Name`` e ``Attribute`` (:func:`nome_de`
e derivados), a busca de argumento nomeado (:func:`argumento_nomeado`) e a de
import de um módulo (:func:`importa_modulo`) passam por aqui.

Os gates que varrem a própria suíte leem ``tests/`` por :func:`textos_dos_testes`
(o texto, para o filtro barato de substring) e :func:`arvore_do_teste` (a
árvore), ambos guardados por processo: cada arquivo é analisado uma vez por
worker do xdist, por mais gates que caiam nele. O gate de
``tests/test_ast_do_pacote.py`` recusa, fora daqui, ``ast.parse`` sobre a
leitura de um arquivo e ``ast.parse`` na mesma função que lê
:func:`textos_dos_testes`; as exceções ficam nomeadas nele.
"""

import ast
import functools
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeGuard, TypeVar

from juscraper.common.datas import FORMATO_DATA_BR

RAIZ_PACOTE = Path(__file__).resolve().parents[1] / "src" / "juscraper"
RAIZ_TESTES = Path(__file__).resolve().parent

Funcao = ast.FunctionDef | ast.AsyncFunctionDef
MODULO = "<módulo>"


def arquivos_do_pacote() -> Iterator[tuple[Path, str]]:
    """``(arquivo, caminho relativo a src/juscraper)`` de cada ``.py`` do pacote, em ordem."""
    for arquivo in sorted(RAIZ_PACOTE.rglob("*.py")):
        yield arquivo, arquivo.relative_to(RAIZ_PACOTE).as_posix()


@functools.cache
def textos_dos_testes() -> dict[str, str]:
    """``{caminho relativo a tests/: texto}`` de cada ``.py`` da suíte, em ordem, lidos uma vez por processo."""
    return {
        arquivo.relative_to(RAIZ_TESTES).as_posix(): arquivo.read_text(encoding="utf-8")
        for arquivo in sorted(RAIZ_TESTES.rglob("*.py"))
    }


@functools.cache
def arvore_do_teste(rel: str) -> ast.Module:
    """A árvore de ``tests/<rel>``, analisada uma vez por processo; só para leitura.

    Lê o próprio arquivo, e não :func:`textos_dos_testes`: o gate de uma pasta
    ou de poucos arquivos não paga a leitura da suíte inteira.
    """
    arquivo = RAIZ_TESTES / rel
    return ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))


def imports_do_teste(rel: str) -> tuple[ast.Import | ast.ImportFrom, ...]:
    """Os ``import`` de ``tests/<rel>``, de uma árvore que não fica guardada.

    Para o gate de duplicação, que lê os cerca de 650 arquivos das pastas e só
    quer as linhas de ``import``: com :func:`arvore_do_teste`, as árvores
    ocupariam cerca de 140 MB em cada worker até o fim da suíte.
    """
    arquivo = RAIZ_TESTES / rel
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
    return tuple(no for no in ast.walk(arvore) if isinstance(no, ast.Import | ast.ImportFrom))


@functools.cache
def textos_do_pacote() -> dict[str, str]:
    """``{caminho relativo a src/juscraper: texto}`` de cada ``.py`` do pacote, em ordem, lidos uma vez por processo."""
    return {rel: arquivo.read_text(encoding="utf-8") for arquivo, rel in arquivos_do_pacote()}


@functools.cache
def arvore_do_pacote(rel: str) -> ast.Module:
    """A árvore de ``src/juscraper/<rel>``, analisada uma vez por processo; só para leitura."""
    return ast.parse(textos_do_pacote()[rel], filename=str(RAIZ_PACOTE / rel))


def arvores_do_pacote_com(*pistas: str, prefixos: tuple[str, ...] = ()) -> dict[str, ast.Module]:
    """``{caminho relativo: árvore}`` só dos módulos de ``src/juscraper`` que casam com ``prefixos`` e ``pistas``.

    Sem ``pistas`` nem ``prefixos``, devolve o pacote inteiro. O filtro de texto só pode descartar o arquivo sem um
    trecho que todo achado da regra contém.
    """
    return {
        rel: arvore_do_pacote(rel)
        for rel, texto in textos_do_pacote().items()
        if (not prefixos or rel.startswith(prefixos)) and (not pistas or any(pista in texto for pista in pistas))
    }


@functools.cache
def arvores_do_pacote() -> dict[str, ast.Module]:
    """``{caminho relativo: árvore}`` de cada ``.py`` do pacote, lidas uma vez por processo; só para leitura."""
    return {rel: arvore_do_pacote(rel) for rel in textos_do_pacote()}


_Achado = TypeVar("_Achado")


def achados_no_pacote(
    regra: Callable[[ast.Module], list[_Achado]], *, pistas: tuple[str, ...] = ()
) -> dict[str, list[_Achado]]:
    """Aplica a regra a todo o pacote (ou só aos arquivos que trazem alguma das ``pistas``) e devolve os achados."""
    arvores = arvores_do_pacote_com(*pistas)
    return {caminho: achados for caminho, arvore in arvores.items() if (achados := regra(arvore))}


def achados_nos_raspadores(
    regra: Callable[[ast.Module], list[_Achado]], *, pistas: tuple[str, ...] = ()
) -> dict[str, list[_Achado]]:
    """Aplica a regra aos tribunais e agregadores e devolve só os arquivos com ocorrências."""
    arvores = arvores_do_pacote_com(*pistas, prefixos=("courts/", "aggregators/"))
    return {caminho: achados for caminho, arvore in arvores.items() if (achados := regra(arvore))}


def fora_das_excecoes(
    achados: dict[str, list[_Achado]], excecoes: dict[str, tuple[int, str]]
) -> dict[str, list[_Achado]]:
    """Os arquivos cujo número de achados difere do das ``excecoes`` (caminho -> (ocorrências, motivo)).

    Também a exceção sem achado, que não vale mais e sai da lista.
    """
    return {
        caminho: achados.get(caminho, [])
        for caminho in achados.keys() | excecoes.keys()
        if len(achados.get(caminho, [])) != excecoes.get(caminho, (0, ""))[0]
    }


@functools.cache
def nos_da_arvore(arvore: ast.AST) -> tuple[ast.AST, ...]:
    """Os nós de ``arvore`` na ordem de :func:`ast.walk`, caminhados uma vez por processo; só para leitura.

    O gate que lê o módulo inteiro usa este em vez de ``ast.walk(arvore)``; a
    árvore é a chave do cache, pela identidade. O ganho é nas árvores de
    :func:`arvores_do_pacote`: o trecho de ``ast.parse`` do metateste é uma
    árvore nova a cada vez. Subárvore (o corpo de um ``except``, uma função)
    continua com ``ast.walk``.
    """
    return tuple(ast.walk(arvore))


@functools.cache
def nos_com_escopo(arvore: ast.AST) -> tuple[tuple[str, ast.AST, Funcao | None], ...]:
    """Cada nó de ``arvore`` com o nome qualificado do escopo e a função mais interna que o contém.

    O nome junta as classes e funções que envolvem o nó (``"C.m"``), ou é
    ``"<módulo>"`` fora delas. A definição de classe ou função sai com o nome
    de quem a contém, e o corpo dela, com o nome dela.
    """
    resultado: list[tuple[str, ast.AST, Funcao | None]] = []
    pilha: list[tuple[str, ast.AST, Funcao | None]] = [
        (MODULO, filho, None) for filho in reversed(list(ast.iter_child_nodes(arvore)))
    ]
    while pilha:
        escopo, no, funcao = pilha.pop()
        resultado.append((escopo, no, funcao))
        funcao_filho: Funcao | None
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            escopo_filho, funcao_filho = nome_qualificado(escopo, no), no
        elif isinstance(no, ast.ClassDef):
            escopo_filho, funcao_filho = nome_qualificado(escopo, no), funcao
        else:
            escopo_filho, funcao_filho = escopo, funcao
        pilha.extend((escopo_filho, filho, funcao_filho) for filho in reversed(list(ast.iter_child_nodes(no))))
    return tuple(resultado)


def nomes_publicos(arvore: ast.Module) -> set[str]:
    """Funções, classes e constantes públicas definidas no nível de módulo de ``arvore``."""
    return {nome for nome in nomes_do_modulo(arvore) if not nome.startswith("_")}


def nomes_do_modulo(arvore: ast.Module) -> set[str]:
    """Funções, classes e constantes definidas no nível de módulo de ``arvore``, públicas ou não."""
    nomes: set[str] = set()
    for no in arvore.body:
        if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            nomes.add(no.name)
        elif isinstance(no, ast.Assign):
            nomes.update(alvo.id for alvo in no.targets if isinstance(alvo, ast.Name))
        elif isinstance(no, ast.AnnAssign) and isinstance(no.target, ast.Name):
            nomes.add(no.target.id)
    return nomes


def nome_de(no: ast.AST) -> str | None:
    """O nome solto (``OSError``) ou o atributo (``download.ErroDeGravacaoError`` dá ``ErroDeGravacaoError``).

    ``None`` quando ``no`` não é ``ast.Name`` nem ``ast.Attribute``.
    """
    if isinstance(no, ast.Name):
        return no.id
    return no.attr if isinstance(no, ast.Attribute) else None


def nomes_em(no: ast.AST) -> set[str]:
    """Os nomes de :func:`nome_de` em ``no`` e nos nós dentro dele."""
    return {nome for filho in ast.walk(no) if (nome := nome_de(filho))}


def nome_chamado(no: ast.AST) -> str | None:
    """O nome da função chamada em ``no`` (``f(...)``, ``x.f(...)``, ``F[T](...)``); ``None`` quando não é chamada."""
    if not isinstance(no, ast.Call):
        return None
    return nome_de(no.func.value if isinstance(no.func, ast.Subscript) else no.func)  # ``Classe[T](...)`` conta


def getattr_de(no: ast.AST, atributo: str) -> ast.expr | None:
    """O objeto de ``getattr(<objeto>, "<atributo>", ...)``; ``None`` quando ``no`` não é essa chamada."""
    if not isinstance(no, ast.Call) or nome_chamado(no) != "getattr" or len(no.args) < 2:
        return None
    nome = no.args[1]
    return no.args[0] if isinstance(nome, ast.Constant) and nome.value == atributo else None


def importa_modulo(no: ast.AST, modulo: str) -> TypeGuard[ast.Import | ast.ImportFrom]:
    """``import modulo``, ``import modulo.x`` ou ``from modulo[.x] import ...``, com ou sem ``as``.

    ``modulo`` pode ter ponto (``lxml.cssselect``), e então conta também
    ``from lxml import cssselect``. O import relativo (``from .modulo import ...``)
    não conta: ``modulo`` é o nome absoluto.
    """
    if isinstance(no, ast.Import):
        nomes = [alias.name for alias in no.names]
    elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
        nomes = [no.module, *(f"{no.module}.{alias.name}" for alias in no.names)]
    else:
        return False
    return any(nome == modulo or nome.startswith(f"{modulo}.") for nome in nomes)


#: As dataclasses que levam a opção de um laço (``OpcoesDaColeta`` e as dos próximos laços).
OPCOES_DOS_LACOS = frozenset({"OpcoesDaColeta", "OpcoesDoLaco", "OpcoesDaPasta"})


def argumento_nomeado(chamada: ast.Call, nome: str) -> ast.expr | None:
    """O valor passado em ``nome=`` na chamada; ``None`` quando ela não passa ``nome`` por nome.

    A opção que o helper recebe numa dataclass de opções (``OpcoesDaColeta(retomada=...)``) conta como passada
    à chamada que a recebe.
    """
    if (direto := next((kw.value for kw in chamada.keywords if kw.arg == nome), None)) is not None:
        return direto
    opcoes = (
        arg
        for arg in (*chamada.args, *(kw.value for kw in chamada.keywords))
        if isinstance(arg, ast.Call) and nome_chamado(arg) in OPCOES_DOS_LACOS
    )
    return next((valor for arg in opcoes if (valor := argumento_nomeado(arg, nome)) is not None), None)


# Conversores da data do usuário em ``common/datas.py``.
CONVERSORES_DA_DATA_DO_USUARIO = frozenset({"coerce_brazilian_date", "to_br_date"})


def e_formato_br(no: ast.AST) -> bool:
    """``"%d/%m/%Y..."`` escrito no literal ou ``FORMATO_DATA_BR``."""
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value.startswith(FORMATO_DATA_BR)
    return isinstance(no, ast.Name) and no.id == "FORMATO_DATA_BR"


def nome_qualificado(escopo: str, definicao: Funcao | ast.ClassDef) -> str:
    """O nome qualificado de ``definicao``, achada por :func:`nos_com_escopo` em ``escopo``."""
    return definicao.name if escopo == MODULO else f"{escopo}.{definicao.name}"


def nome_levantado(no: ast.AST) -> str | None:
    """O nome da exceção em ``raise X`` ou ``raise X(...)``; ``None`` fora de ``raise`` ou sem nome simples."""
    if not isinstance(no, ast.Raise):
        return None
    alvo = no.exc.func if isinstance(no.exc, ast.Call) else no.exc
    return alvo.id if isinstance(alvo, ast.Name) else None


def levanta_not_implemented(no: ast.AST) -> TypeGuard[ast.Raise]:
    """``raise NotImplementedError`` ou ``raise NotImplementedError(...)``."""
    return nome_levantado(no) == "NotImplementedError"


def e_stub(funcao: Funcao) -> bool:
    """Stub: corpo só com a docstring e ``raise NotImplementedError``."""
    corpo = funcao.body
    if isinstance(corpo[0], ast.Expr) and isinstance(corpo[0].value, ast.Constant):
        corpo = corpo[1:]
    return len(corpo) == 1 and levanta_not_implemented(corpo[0])
