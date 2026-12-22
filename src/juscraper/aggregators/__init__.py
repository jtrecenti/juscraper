"""Agregadores; a interface pública é ``jus.scraper(<sigla>, **kwargs)``.

A implementação de cada raspador fica em
``juscraper.aggregators.<sigla_agregador>.client.<Nome>Scraper``.
"""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .datajud import DatajudScraper
    from .jusbr import JusbrScraper

_MODULOS = {"DatajudScraper": ".datajud", "JusbrScraper": ".jusbr"}

__all__ = [
    "DatajudScraper",
    "JusbrScraper",
]


def __getattr__(name: str) -> type:
    """Resolve ``DatajudScraper`` e ``JusbrScraper`` sob demanda, sem carregar os dois raspadores no import."""
    if name not in _MODULOS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    valor: type = getattr(import_module(_MODULOS[name], __name__), name)
    globals()[name] = valor
    return valor


def __dir__() -> list[str]:
    """Inclui os símbolos carregados sob demanda em ``dir(juscraper.aggregators)``."""
    return sorted({*globals(), *__all__})
