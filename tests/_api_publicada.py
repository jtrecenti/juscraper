"""O que a referência do quartodoc publica, lido pelo griffe como o quartodoc lê.

Os testes de docstring que valem só para a API publicada (seções Args/Returns,
língua, exemplos) partem daqui: cada entrada de ``quartodoc.sections`` em
``docs/_quarto.yml`` e, nas classes, os métodos públicos que a página mostra,
inclusive os herdados quando a seção declara ``include_inherited``. Como o
quartodoc, o griffe não carrega ``juscraper.core`` (subpacote sem
``__init__.py``), então ``set_verbose`` e ``set_download_path`` da base comum
não aparecem nas páginas, a menos que a classe os redefina.
"""

import ast
import logging
import textwrap
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache

import griffe

from tests._ast_do_pacote import RAIZ_PACOTE
from tests._ast_do_pacote import e_stub as _e_stub
from tests._helpers import entradas_publicadas


@dataclass(frozen=True)
class Publicado:
    """Objeto que a referência publica, com as páginas em que aparece."""

    objeto: griffe.Object
    paginas: tuple[str, ...]

    @property
    def rotulo(self) -> str:
        """``Classe.metodo`` (ou o nome da função), seguido do arquivo e da linha da definição."""
        objeto = self.objeto
        caminho = objeto.filepath
        arquivo = caminho.relative_to(RAIZ_PACOTE.parents[1]) if not isinstance(caminho, list) else ""
        dono = objeto.parent
        nome = objeto.name if dono is None or dono.is_module else f"{dono.name}.{objeto.name}"
        return f"{nome} ({arquivo}:{objeto.lineno})"


@cache
def pacote() -> griffe.Module:
    """O pacote carregado pelo griffe com o parser Google, como em ``docs/_quarto.yml``."""
    modulo = griffe.load("juscraper", search_paths=[str(RAIZ_PACOTE.parent)], docstring_parser="google")
    assert isinstance(modulo, griffe.Module)
    return modulo


def _membros_publicos(classe: griffe.Class, *, herdados: bool) -> list[griffe.Object]:
    membros = classe.all_members if herdados else classe.members
    publicos = []
    for nome, membro in membros.items():
        if nome.startswith("_"):
            continue
        alvo = membro.final_target if isinstance(membro, griffe.Alias) else membro
        if isinstance(alvo, griffe.Function):
            publicos.append(alvo)
    return publicos


@cache
def objetos_publicados() -> tuple[Publicado, ...]:
    """Funções, classes e métodos publicados, um por definição (o herdado conta uma vez)."""
    raiz = pacote()
    por_caminho: dict[str, tuple[griffe.Object, list[str]]] = {}
    for caminho, herdados in entradas_publicadas():
        entrada = raiz[caminho.removeprefix("juscraper.")]
        alvo = entrada.final_target if isinstance(entrada, griffe.Alias) else entrada
        objetos = [alvo]
        if isinstance(alvo, griffe.Class):
            objetos += _membros_publicos(alvo, herdados=herdados)
        for objeto in objetos:
            por_caminho.setdefault(objeto.path, (objeto, []))[1].append(caminho)
    return tuple(Publicado(objeto, tuple(paginas)) for objeto, paginas in por_caminho.values())


def metodos_publicados() -> list[Publicado]:
    """Só as funções e os métodos de :func:`objetos_publicados`."""
    return [publicado for publicado in objetos_publicados() if isinstance(publicado.objeto, griffe.Function)]


def e_stub(funcao: griffe.Function) -> bool:
    """Corpo só com a docstring e ``raise NotImplementedError``, pela regra de ``test_notimplemented_so_em_stub``."""
    definicao = ast.parse(textwrap.dedent(funcao.source)).body[0]
    assert isinstance(definicao, (ast.FunctionDef, ast.AsyncFunctionDef))
    return _e_stub(definicao)


@contextmanager
def _griffe_sem_avisos() -> Iterator[None]:
    """Cala o WARNING que o griffe emite ao ler cada ``**kwargs`` sem anotação, só durante a leitura."""
    registro = logging.getLogger("griffe")
    nivel = registro.level
    registro.setLevel(logging.ERROR)
    try:
        yield
    finally:
        registro.setLevel(nivel)


def secoes(objeto: griffe.Object) -> list[griffe.DocstringSection]:
    """Seções da docstring como o parser Google do griffe as lê; vazio sem docstring."""
    if objeto.docstring is None:
        return []
    with _griffe_sem_avisos():
        lidas: list[griffe.DocstringSection] = objeto.docstring.parsed
    return lidas
