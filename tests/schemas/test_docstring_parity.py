"""Confere a remissão à página de filtros gerada dos schemas, ou a lista manual, e os pares de métodos."""

from __future__ import annotations

import importlib
import inspect
import re
import types
import typing
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, Literal

import griffe
import pytest

from juscraper import _SCRAPERS
from tests._helpers import classe_da_sigla
from tests._tooling import carregar_script
from tests.schemas._registro import aceita_kwargs, is_stub, modulos, parametros_explicitos, resolve, schemas_mapeados

#: O gerador da página de filtros (``docs/filtros.qmd``): seções, âncoras e tipo aceito de cada filtro.
filtros = carregar_script("docs_filtros", Path(__file__).resolve().parents[2] / "docs" / "_filtros.py")

# Parametros explicitos da assinatura — citados na docstring na secao
# ``Args:`` mas nao sao filtros via ``**kwargs``.
EXPLICIT_PARAMS = frozenset({"pesquisa", "paginas", "diretorio"})


def _casos() -> list:
    """Um caso por método com ``**kwargs`` e schema mapeado em ``EXPECTED_*_SCHEMAS``.

    O caso fica na classe que define o método: o ``cjsg`` herdado pelos cinco
    eSAJ-puros conta uma vez, em ``EsajSearchScraper``. Método de mixin com dois
    schemas (o ``auth_govbr`` de JusBR e PDPJ) é conferido contra os dois.
    """
    casos = set()
    for par in schemas_mapeados():
        dono = next(classe for classe in par.raspador.__mro__ if par.endpoint in vars(classe))
        if aceita_kwargs(vars(dono)[par.endpoint]):
            casos.add((dono.__module__, dono.__qualname__, par.endpoint, par.modulo, par.classe))
    return [pytest.param(*caso, id=f"{caso[1]}.{caso[2]}-{caso[4]}") for caso in sorted(casos)]


CASES = _casos()
EM_CASES = {tuple(p.values[:3]) for p in CASES}
_POR_CASO = pytest.mark.parametrize(
    ("scraper_module", "scraper_class", "endpoint", "schema_module", "schema_class"),
    CASES,
)

# Captura nomes em backticks duplos (RST inline literal). Cobre tanto
# "* ``foo`` (tipo): ..." quanto "* ``foo`` / ``bar``".
_NAME_RE = re.compile(r"``(\w+)``")
_BULLET_LINE_RE = re.compile(r"^\s*\*\s+")
# Tipo entre parenteses no comeco do texto, que pode ocupar mais de uma linha.
_TYPE_RE = re.compile(r"\(([^)]*)\)")


def _kwargs_bullets(doc: str) -> list[str]:
    """Bullets da seção ``**kwargs:`` da docstring ``doc`` (já sem margem), com as linhas de continuação.

    A região começa em ``**kwargs:`` e termina na primeira linha sem recuo,
    que é a próxima seção (``Aliases deprecados``, ``Raises``, ``Avisos``...).
    """
    in_kwargs = False
    bullets: list[str] = []
    recuo = 0
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.startswith("**kwargs"):
            in_kwargs = True
            continue
        if not in_kwargs:
            continue
        if stripped and not line.startswith(" "):
            break
        if _BULLET_LINE_RE.match(line):
            recuo = len(line) - len(line.lstrip())
            bullets.append(_BULLET_LINE_RE.sub("", line))
        elif bullets and stripped and len(line) - len(line.lstrip()) > recuo:
            bullets[-1] += "\n" + stripped
    return bullets


def docstring_bullets(doc: str) -> dict[str, str | None]:
    """Map filter names to declared types in the ``**kwargs`` section of ``doc`` (sem margem).

    Em cada bullet, captura apenas os nomes que aparecem **antes** do
    primeiro ``(`` (tipo) ou ``:`` (descrição), para que defaults citados em
    backticks na descrição (ex.: ``True``, ``acordao``) não sejam confundidos
    com nomes de filtro. O tipo é o texto entre os parênteses logo após os
    nomes, ainda que na linha de continuação (ex.: ``int | str``), ou
    ``None`` se o bullet não declara tipo.
    """
    bullets: dict[str, str | None] = {}
    for bullet in _kwargs_bullets(doc):
        primeira, _, resto = bullet.partition("\n")
        cut = min((pos for pos in (primeira.find("("), primeira.find(":")) if pos != -1), default=len(primeira))
        # Os nomes ficam na primeira linha; o tipo pode abrir a continuação.
        tipo = _TYPE_RE.match(primeira[cut:] or resto)
        declared = " ".join(tipo.group(1).split()) if tipo else None
        for name in _NAME_RE.findall(primeira[:cut]):
            bullets.setdefault(name, declared)
    return bullets


def _args_documentados(method) -> set[str]:
    """Nomes das entradas de ``Args:``, lidos pelo parser Google do griffe, como faz o quartodoc."""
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
        assert f"({filtros.REMISSAO}{schema_class})" in doc, (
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
        "Atualize uma das duas pontas (ver docs/_dev/docstrings.md > "
        "Docstrings de métodos públicos com kwargs > Filtros e aliases)."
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
        "Campo que aceita mais que a anotação declara o tipo em json_schema_input_type, no schema "
        "(docs/_dev/docstrings.md > Tipo dos filtros em **kwargs)."
    )


@cache
def _metodos_publicos_do_pacote() -> tuple[tuple[str, str, type, str], ...]:
    """``(módulo, nome da classe, classe, método)`` de cada método público do pacote.

    Só o método definido na própria classe: o herdado já é coberto pela classe
    que o define.
    """
    return tuple(
        (mod.__name__, class_name, klass, name)
        for mod in modulos()
        for class_name, klass in vars(mod).items()
        if inspect.isclass(klass) and klass.__module__ == mod.__name__
        for name, attr in vars(klass).items()
        if not name.startswith("_") and callable(attr)
    )


def _casos_irmaos(sufixo: str, irmao: str, condicao) -> list:
    """``pytest.param(módulo, classe, método, irmão)`` de cada método com ``sufixo`` cujo irmão satisfaz ``condicao``.

    O irmão é o nome sem ``sufixo`` mais ``irmao`` (``cjsg_download`` -> ``cjsg``;
    ``cjsg_parse`` -> ``cjsg_download``).
    """
    return [
        pytest.param(
            modulo, class_name, name, nome_irmao, id=f"{modulo.removeprefix('juscraper.')}.{class_name}.{name}"
        )
        for modulo, class_name, klass, name in sorted(_metodos_publicos_do_pacote(), key=lambda m: (m[0], m[1], m[3]))
        if name.endswith(sufixo)
        if (alvo := getattr(klass, nome_irmao := name.removesuffix(sufixo) + irmao, None)) and condicao(alvo)
    ]


@pytest.mark.parametrize(
    ("module_path", "class_name", "metodo", "irmao"),
    _casos_irmaos("_download", "", aceita_kwargs) + _casos_irmaos("_parse", "_download", callable),
)
def test_metodo_cita_o_irmao(module_path, class_name, metodo, irmao):
    """O download remete aos filtros do principal e o parse, ao download que produz sua entrada."""
    classe = getattr(importlib.import_module(module_path), class_name)
    assert f":meth:`{irmao}`" in (inspect.getdoc(getattr(classe, metodo)) or ""), f"{class_name}.{metodo}"


#: Método público com ``**kwargs`` que fica fora de ``CASES``, com o motivo.
#: Só entra aqui o que não tem filtros a conferir contra um schema; método com
#: schema entra no mapa ``EXPECTED_*_SCHEMAS`` de ``tests/schemas/_registro``.
SEM_PARIDADE: dict[tuple[str, str, str], str] = {}


def _metodos_com_kwargs() -> set[tuple[str, str, str]]:
    """Métodos públicos com ``**kwargs`` da hierarquia de cada raspador registrado.

    Devolve ``(módulo, classe, método)`` pela classe que define o método, como
    ``CASES`` registra: o herdado conta uma vez, na classe base ou no mixin.
    Os ``*_download`` ficam com :func:`test_metodo_cita_o_irmao`,
    e os stubs, que só levantam ``NotImplementedError``, ficam de fora.
    """
    metodos = set()
    for sigla in _SCRAPERS:
        for classe in classe_da_sigla(sigla).__mro__[:-1]:
            for nome_metodo, bruto in vars(classe).items():
                atributo = bruto.__func__ if isinstance(bruto, (classmethod, staticmethod)) else bruto
                if nome_metodo.startswith("_") or nome_metodo.endswith("_download") or not callable(atributo):
                    continue
                if aceita_kwargs(atributo) and not is_stub(atributo):
                    metodos.add((classe.__module__, classe.__qualname__, nome_metodo))
    return metodos


def test_metodo_publico_com_kwargs_tem_paridade_registrada():
    """Todo método público com ``**kwargs`` está em ``CASES`` ou em ``SEM_PARIDADE``.

    Sem isso, um endpoint novo, ou um existente esquecido, fica com a lista de
    filtros da docstring livre para divergir do schema.
    """
    achados = _metodos_com_kwargs()
    faltam = achados - EM_CASES - set(SEM_PARIDADE)
    sobram = set(SEM_PARIDADE) - achados
    assert not faltam | sobram, (
        "Métodos públicos com **kwargs sem paridade registrada (mapear o schema em "
        "EXPECTED_*_SCHEMAS de tests/schemas/_registro, ou incluir em SEM_PARIDADE, com o motivo):\n"
        + "".join(f"  {'.'.join(m)}\n" for m in sorted(faltam))
        + ("Entradas de SEM_PARIDADE que não existem mais:\n" if sobram else "")
        + "".join(f"  {'.'.join(m)}\n" for m in sorted(sobram))
    )
