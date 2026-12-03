"""Simula um extra opcional não instalado (fixture ``extra_ausente`` do ``conftest.py``).

``None`` em ``sys.modules`` faz o ``import`` do módulo levantar ``ImportError``
(``ModuleNotFoundError``) mesmo com o pacote instalado, antes de importar o
pacote de cima: ``"playwright.sync_api"`` basta para o ``from playwright.sync_api import``.
"""
from __future__ import annotations

import sys

import pytest


def simular_extra_ausente(monkeypatch: pytest.MonkeyPatch, *modulos: str) -> None:
    """Faz o ``import`` de cada um de ``modulos`` levantar ``ImportError`` até o fim do teste."""
    for modulo in modulos:
        monkeypatch.setitem(sys.modules, modulo, None)
