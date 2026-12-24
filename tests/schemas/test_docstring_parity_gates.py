"""Gates da paridade docstring/schema, que listam os métodos do pacote.

Todo método público com ``**kwargs`` está nos casos de paridade (``casos_de_paridade``) ou em ``SEM_PARIDADE``, e o
download e o parse remetem ao método irmão. A paridade de cada caso fica em
``tests/schemas/test_docstring_parity.py``.
"""

from __future__ import annotations

import importlib
import inspect
from functools import cache

import pytest

from juscraper import _SCRAPERS
from tests._helpers import classe_da_sigla
from tests.schemas._docstring_parity import casos_de_paridade
from tests.schemas._registro import aceita_kwargs, is_stub, modulos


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


#: Método público com ``**kwargs`` que fica fora de ``casos_de_paridade``, com o motivo.
#: Só entra aqui o que não tem filtros a conferir contra um schema; método com
#: schema entra no mapa ``EXPECTED_*_SCHEMAS`` de ``tests/schemas/_registro``.
SEM_PARIDADE: dict[tuple[str, str, str], str] = {
    ("juscraper.courts.tjsp.eproc.raspador", "EprocTJSPMixin", "listar_facetas_eproc"): (
        "os filtros são os do eproc no cjpg ou no cjsg, conforme ``grau``, e a paridade é conferida nesses dois"
    ),
}


def _metodos_com_kwargs() -> set[tuple[str, str, str]]:
    """Métodos públicos com ``**kwargs`` da hierarquia de cada raspador registrado.

    Devolve ``(módulo, classe, método)`` pela classe que define o método, como
    ``casos_de_paridade`` registra: o herdado conta uma vez, na classe base ou no mixin.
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
    """Todo método público com ``**kwargs`` está em ``casos_de_paridade`` ou em ``SEM_PARIDADE``.

    Sem isso, um endpoint novo, ou um existente esquecido, fica com a lista de
    filtros da docstring livre para divergir do schema.
    """
    achados = _metodos_com_kwargs()
    em_casos = {tuple(p.values[:3]) for p in casos_de_paridade()}
    faltam = achados - em_casos - set(SEM_PARIDADE)
    sobram = set(SEM_PARIDADE) - achados
    assert not faltam | sobram, (
        "Métodos públicos com **kwargs sem paridade registrada (mapear o schema em "
        "EXPECTED_*_SCHEMAS de tests/schemas/_registro, ou incluir em SEM_PARIDADE, com o motivo):\n"
        + "".join(f"  {'.'.join(m)}\n" for m in sorted(faltam))
        + ("Entradas de SEM_PARIDADE que não existem mais:\n" if sobram else "")
        + "".join(f"  {'.'.join(m)}\n" for m in sorted(sobram))
    )
