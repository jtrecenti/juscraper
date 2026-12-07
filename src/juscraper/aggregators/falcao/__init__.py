"""Exports FalcaoScraper and the errors of the backend's HTTP 400 (passing failure and refused search)."""
from .client import FalcaoScraper
from .download import BuscaRecusadaPeloBackendError, FalhaPassageiraDoBackendError

__all__ = ["BuscaRecusadaPeloBackendError", "FalcaoScraper", "FalhaPassageiraDoBackendError"]
