"""Exports FalcaoScraper and the error of the backend's passing HTTP 400 for easier access."""
from .client import FalcaoScraper
from .download import FalhaPassageiraDoBackendError

__all__ = ["FalcaoScraper", "FalhaPassageiraDoBackendError"]
