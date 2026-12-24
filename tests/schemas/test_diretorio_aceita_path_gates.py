"""Gate do ``diretorio``: todo método público que o recebe declara um tipo com ``str`` e ``Path``.

Um ``diretorio: str | None`` novo reprova aqui: o editor e o mypy de quem usa recusariam o ``Path`` que o método
aceita. O schema com o campo fica em ``tests/schemas/test_diretorio_aceita_path.py``.
"""
from __future__ import annotations

import inspect
import typing
from pathlib import Path

import pytest

from tests.schemas._registro import metodos_publicos, raspadores


def _metodos_com_diretorio() -> list[tuple[str, object]]:
    casos = {}
    for raspador in raspadores().values():
        for nome, chave in metodos_publicos(raspador).items():
            metodo = getattr(raspador, nome)
            if "diretorio" in inspect.signature(metodo).parameters:
                casos[chave] = metodo
    return sorted(casos.items())


METODOS_COM_DIRETORIO = _metodos_com_diretorio()


def test_ha_metodos_com_diretorio():
    """Sem casos, o teste abaixo passaria vazio."""
    assert len(METODOS_COM_DIRETORIO) >= 20


@pytest.mark.parametrize(("chave", "metodo"), METODOS_COM_DIRETORIO, ids=[chave for chave, _ in METODOS_COM_DIRETORIO])
def test_metodo_publico_declara_diretorio_com_path(chave, metodo):
    anotacao = typing.get_type_hints(metodo)["diretorio"]
    tipos = typing.get_args(anotacao) or (anotacao,)
    assert {str, Path} <= set(tipos), f"{chave}: diretorio deve ser str | Path (| None), e não {anotacao}"
