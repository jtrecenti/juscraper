"""Confere a remissão à página de filtros gerada dos schemas, ou a lista manual, e o tipo de cada filtro.

Os casos saem de ``casos_de_paridade`` (``tests/schemas/_docstring_parity.py``). A remissão entre os pares de
métodos e o método com ``**kwargs`` fora dos casos, que listam os métodos do pacote, ficam em
``tests/schemas/test_docstring_parity_gates.py``.
"""

from __future__ import annotations

import importlib
import inspect
import types
import typing
from datetime import date
from pathlib import Path
from typing import Any, Literal

import griffe
import pytest

from tests.schemas._docstring_parity import casos_de_paridade, docstring_bullets
from tests.schemas._filtros_docs import filtros
from tests.schemas._registro import parametros_explicitos, resolve

# Parametros explicitos da assinatura — citados na docstring na secao
# ``Args:`` mas nao sao filtros via ``**kwargs``.
EXPLICIT_PARAMS = frozenset({"pesquisa", "paginas", "diretorio"})


CASES = casos_de_paridade()
_POR_CASO = pytest.mark.parametrize(
    ("scraper_module", "scraper_class", "endpoint", "schema_module", "schema_class"),
    CASES,
)


def _args_documentados(method) -> set[str]:
    """Nomes das entradas de ``Args:``, lidos pelo parser Google do griffe."""
    doc = inspect.getdoc(method) or ""
    secoes = griffe.Docstring(doc, parser="google").parse()
    return {
        entrada.name.lstrip("*")
        for secao in secoes
        if isinstance(secao, griffe.DocstringSectionParameters)
        for entrada in secao.value
    }


@_POR_CASO
def test_docstring_lists_schema_fields(
    scraper_module, scraper_class, endpoint, schema_module, schema_class,
):
    """Cada campo do schema está documentado: em ``Args:``, se é parâmetro da assinatura, ou em ``**kwargs``.

    Os de ``**kwargs`` ficam na seção do schema na página de filtros, quando a
    docstring remete a ela; senão, num bullet cada um (a lista manual, até o
    método migrar).
    """
    mod = importlib.import_module(scraper_module)
    method = getattr(getattr(mod, scraper_class), endpoint)
    doc = inspect.getdoc(method) or ""

    explicitos = parametros_explicitos(method)
    schema = resolve(schema_module, schema_class)
    todos = set(schema.model_fields)
    sem_args = (todos & explicitos) - _args_documentados(method)
    if filtros.REMISSAO in doc:
        assert filtros.secao_do_schema(schema_class) is not None, f"{schema_class} não tem seção na página de filtros"
        assert f":class:`{schema_class}`" in doc, f"{scraper_class}.{endpoint} não cita :class:`{schema_class}`"
        assert schema_class in filtros.ancoras_citadas(doc), (
            f"{scraper_class}.{endpoint} não remete à seção ({filtros.REMISSAO}{schema_class})"
        )
        assert not docstring_bullets(doc), f"{scraper_class}.{endpoint}: com a remissão, a lista manual sai"
        assert not sem_args, f"{scraper_class}.{endpoint}: parâmetros sem entrada em Args: {sorted(sem_args)}"
        return
    fields = todos - EXPLICIT_PARAMS - explicitos
    bullets = set(docstring_bullets(doc)) - EXPLICIT_PARAMS

    schema_only = fields - bullets
    docstring_only = bullets - fields

    assert not schema_only | docstring_only | sem_args, (
        f"{scraper_class}.{endpoint} — paridade docstring/schema falhou:\n"
        f"  campos no schema {schema_class} mas nao na docstring: "
        f"{sorted(schema_only) or '-'}\n"
        f"  bullets na docstring mas nao no schema: "
        f"{sorted(docstring_only) or '-'}\n"
        f"  parametros da assinatura, campos do schema, sem entrada em Args: "
        f"{sorted(sem_args) or '-'}\n"
        f"  schema = {schema_module}:{schema_class}\n"
        f"  metodo = {scraper_class}.{endpoint}\n"
        "Atualize uma das duas pontas: o schema é a fonte dos filtros, e a docstring do método "
        "remete a ele pela linha **kwargs ou lista cada campo."
    )


def _membros(tipo: object) -> frozenset:
    """Forma comparável de um tipo: a ordem da união e o nome do alias não contam.

    Percorre as mesmas formas de ``formatar_tipo`` em ``docs/_filtros.py``; tipo novo entra nas duas.
    """
    origem = typing.get_origin(tipo)
    argumentos = typing.get_args(tipo)
    if origem is typing.Annotated:
        return _membros(argumentos[0])
    if origem in (typing.Union, types.UnionType):
        return frozenset().union(*map(_membros, argumentos))
    if origem is Literal:
        return frozenset((type(valor), valor) for valor in argumentos)
    if tipo is None:
        return frozenset({type(None)})
    if origem is not None:
        return frozenset({(origem, tuple(map(_membros, argumentos)))})
    return frozenset({tipo})


def _avaliar(declarado: str, *modulos) -> object:
    """Avalia o tipo escrito na docstring; aceita os aliases dos módulos (ex.: ``BuscarEm``)."""
    nomes: dict[str, object] = {"Any": Any, "Literal": Literal, "Path": Path, "date": date}
    for modulo in modulos:
        nomes.update(vars(modulo))
    return eval(declarado, nomes)


@_POR_CASO
def test_docstring_declares_schema_types(
    scraper_module, scraper_class, endpoint, schema_module, schema_class,
):
    """O tipo de cada filtro em ``**kwargs`` é o que o schema aceita.

    Esses filtros não têm anotação na assinatura, e a referência publica o
    tipo escrito na docstring. A comparação ignora a ordem da união e aceita
    o nome de um alias (``BuscarEm``) definido no módulo do scraper ou do
    schema no lugar do ``Literal``.
    """
    mod = importlib.import_module(scraper_module)
    schema_mod = importlib.import_module(schema_module)
    method = getattr(getattr(mod, scraper_class), endpoint)
    klass = getattr(schema_mod, schema_class)

    wrong = {}
    for name, declared in docstring_bullets(inspect.getdoc(method) or "").items():
        # Bullet fora do schema fica para test_docstring_lists_schema_fields.
        if name not in klass.model_fields or name in EXPLICIT_PARAMS:
            continue
        expected = filtros.tipo_de_entrada(klass, name)
        try:
            ok = declared is not None and _membros(_avaliar(declared, schema_mod, mod)) == _membros(expected)
        except (SyntaxError, NameError, TypeError):
            ok = False
        if not ok:
            wrong[name] = (declared, filtros.formatar_tipo(expected))

    assert not wrong, (
        f"{scraper_class}.{endpoint} — tipo de filtro na docstring diverge do "
        "schema:\n"
        + "".join(
            f"  ``{name}``: docstring ({declared}), esperado ({expected})\n"
            for name, (declared, expected) in sorted(wrong.items())
        )
        + f"  schema = {schema_module}:{schema_class}\n"
        "Campo que aceita mais que a anotação declara o tipo em json_schema_input_type, no schema."
    )
