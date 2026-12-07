"""Simula um extra opcional não instalado (fixture ``extra_ausente`` do ``conftest.py``) ou instalado e quebrado.

``None`` em ``sys.modules`` faz o ``import`` do módulo levantar ``ImportError``
(``ModuleNotFoundError``) mesmo com o pacote instalado, antes de importar o
pacote de cima: ``"playwright.sync_api"`` basta para o ``from playwright.sync_api import``.

:func:`simular_extra_quebrado` faz o contrário: o pacote existe, e o import
dele falha numa dependência (o ``greenlet`` do Playwright), com o ``name``
dela no ``ImportError``.
"""
from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import sys
import types
from collections.abc import Sequence

import pytest

#: Dependência que :func:`simular_extra_quebrado` põe no ``ModuleNotFoundError``.
DEPENDENCIA_QUEBRADA = "dependencia_quebrada"


def simular_extra_ausente(monkeypatch: pytest.MonkeyPatch, *modulos: str) -> None:
    """Faz o ``import`` de cada um de ``modulos`` levantar ``ImportError`` até o fim do teste."""
    for modulo in modulos:
        monkeypatch.setitem(sys.modules, modulo, None)


class _PacoteQuebrado(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Acha ``pacote`` e seus submódulos, e a execução deles falha ao importar :data:`DEPENDENCIA_QUEBRADA`."""

    def __init__(self, pacote: str) -> None:
        self.pacote = pacote

    def find_spec(
        self, fullname: str, _path: Sequence[str] | None, _target: types.ModuleType | None = None
    ) -> importlib.machinery.ModuleSpec | None:
        if fullname == self.pacote or fullname.startswith(f"{self.pacote}."):
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, _spec: importlib.machinery.ModuleSpec) -> None:
        return None

    def exec_module(self, _module: types.ModuleType) -> None:
        raise ModuleNotFoundError(f"No module named '{DEPENDENCIA_QUEBRADA}'", name=DEPENDENCIA_QUEBRADA)


def simular_extra_quebrado(monkeypatch: pytest.MonkeyPatch, pacote: str) -> None:
    """Faz o ``import`` de ``pacote`` falhar numa dependência dele até o fim do teste."""
    for nome in [n for n in sys.modules if n == pacote or n.startswith(f"{pacote}.")]:
        monkeypatch.delitem(sys.modules, nome)
    monkeypatch.setattr(sys, "meta_path", [_PacoteQuebrado(pacote), *sys.meta_path])
