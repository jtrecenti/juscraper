"""Consulta pública do PJe que consome a API JSON ``/v1`` (TRF1 e TRF3).

As instalações JSF (TRF5 e TJPE) ficam em :mod:`juscraper.courts._trf`.
"""
from .base import PJeAPIScraper
from .download import AplicacaoPJe

__all__ = ["AplicacaoPJe", "PJeAPIScraper"]
