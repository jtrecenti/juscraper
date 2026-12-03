"""Simula um extra opcional não instalado (fixture ``extra_ausente`` do ``conftest.py``).

``None`` em ``sys.modules`` faz o ``import`` do módulo levantar ``ImportError``
mesmo com o pacote instalado. O módulo e os pacotes acima dele saem juntos:
``"playwright.sync_api"`` tira também ``"playwright"``. Os testes não põem
``None`` em ``sys.modules`` à mão; o gate de ``tests/core/test_extra_ausente.py``
reprova.
"""
from __future__ import annotations

import sys

import pytest


def simular_extra_ausente(monkeypatch: pytest.MonkeyPatch, *modulos: str) -> None:
    """Faz o ``import`` de cada um de ``modulos`` levantar ``ImportError`` até o fim do teste."""
    for modulo in modulos:
        partes = modulo.split(".")
        for fim in range(1, len(partes) + 1):
            monkeypatch.setitem(sys.modules, ".".join(partes[:fim]), None)
