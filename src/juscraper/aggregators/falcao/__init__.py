"""Exports FalcaoScraper and the errors of the backend's HTTP 400 (passing failure and refused search)."""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

from .client import FalcaoScraper

if TYPE_CHECKING:
    from .download import BuscaRecusadaPeloBackendError, FalhaPassageiraDoBackendError

_ERROS = frozenset({"BuscaRecusadaPeloBackendError", "FalhaPassageiraDoBackendError"})

__all__ = ["BuscaRecusadaPeloBackendError", "FalcaoScraper", "FalhaPassageiraDoBackendError"]


def __getattr__(name: str) -> object:
    """Carrega os erros de ``.download`` sob demanda, sem puxar ``requests`` na criação do raspador."""
    if name not in _ERROS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    valor = getattr(import_module(".download", __name__), name)
    globals()[name] = valor
    return valor


def __dir__() -> list[str]:
    """Inclui os erros sob demanda em ``dir(juscraper.aggregators.falcao)``."""
    return sorted({*globals(), *__all__})
