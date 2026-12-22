"""O que a referência do site publica, lido pelo griffe com o parser Google.

Os testes de docstring que valem só para a API publicada partem daqui: o
``juscraper.scraper`` e a classe de cada raspador que o ``docs/_gerar.py`` põe
na referência, com os métodos públicos que a página mostra, inclusive os
herdados (``:inherited-members:``), como ``set_verbose`` e ``set_download_path``
da base comum em ``juscraper.core``. O site lê as docstrings pelo napoleon, do
Sphinx; o parser Google do griffe lê as mesmas seções (``Args:``, ``Returns:``,
``Raises:``) e dá a estrutura que os testes conferem.
"""

import ast
import logging
from functools import cache

import griffe

from tests._ast_do_pacote import RAIZ_PACOTE
from tests._ast_do_pacote import e_stub as _e_stub
from tests._helpers import entradas_publicadas


@cache
def pacote() -> griffe.Module:
    """O pacote carregado pelo griffe com o parser Google, o estilo das docstrings do projeto."""
    modulo = griffe.load("juscraper", search_paths=[str(RAIZ_PACOTE.parent)], docstring_parser="google")
    assert isinstance(modulo, griffe.Module)
    return modulo


def _alvo(objeto: griffe.Object | griffe.Alias) -> griffe.Object:
    return objeto.final_target if isinstance(objeto, griffe.Alias) else objeto


@cache
def objetos_publicados() -> tuple[griffe.Object, ...]:
    """Classes, funções e métodos publicados, um por definição (o herdado conta uma vez)."""
    por_caminho: dict[str, griffe.Object] = {}
    for caminho, herdados in entradas_publicadas():
        entrada = _alvo(pacote()[caminho.removeprefix("juscraper.")])
        candidatos = [entrada]
        if isinstance(entrada, griffe.Class):
            membros = entrada.all_members if herdados else entrada.members
            candidatos += [
                alvo
                for nome, membro in membros.items()
                if not nome.startswith("_") and isinstance(alvo := _alvo(membro), griffe.Function)
            ]
        for objeto in candidatos:
            por_caminho.setdefault(objeto.path, objeto)
    return tuple(por_caminho.values())


@cache
def metodos_publicados() -> tuple[griffe.Function, ...]:
    """Só as funções e os métodos de :func:`objetos_publicados`."""
    return tuple(objeto for objeto in objetos_publicados() if isinstance(objeto, griffe.Function))


def rotulo(objeto: griffe.Object) -> str:
    """``Classe.metodo`` (ou o nome da função), seguido do arquivo e da linha da definição."""
    dono = objeto.parent
    nome = objeto.name if dono is None or dono.is_module else f"{dono.name}.{objeto.name}"
    caminho = objeto.filepath
    arquivo = "" if isinstance(caminho, list) else caminho.relative_to(RAIZ_PACOTE.parents[1])
    return f"{nome} ({arquivo}:{objeto.lineno})"


@cache
def e_stub(funcao: griffe.Function) -> bool:
    """Corpo só com a docstring e ``raise NotImplementedError``, pela regra de ``_ast_do_pacote.e_stub``."""
    definicao = ast.parse(funcao.source).body[0]
    assert isinstance(definicao, (ast.FunctionDef, ast.AsyncFunctionDef))
    return _e_stub(definicao)


def secoes(objeto: griffe.Object) -> list[griffe.DocstringSection]:
    """Seções da docstring como o parser Google do griffe as lê; vazio sem docstring.

    O griffe avisa em WARNING cada ``**kwargs`` sem anotação ao ler as seções;
    o aviso fica calado só durante a leitura.
    """
    if objeto.docstring is None:
        return []
    registro = logging.getLogger("griffe")
    nivel = registro.level
    registro.setLevel(logging.ERROR)
    try:
        lidas: list[griffe.DocstringSection] = objeto.docstring.parsed
    finally:
        registro.setLevel(nivel)
    return lidas


def excecoes_em_raises(objeto: griffe.Object) -> list[str]:
    """Nomes das exceções da seção ``Raises:``, como o griffe os lê."""
    return [
        str(excecao.annotation)
        for secao in secoes(objeto)
        if isinstance(secao, griffe.DocstringSectionRaises)
        for excecao in secao.value
    ]
