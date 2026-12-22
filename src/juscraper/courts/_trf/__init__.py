"""Base comum dos raspadores da consulta pública do PJe (TRF5, TJPE); pacote interno.

TRF1 e TRF3 usam a API JSON do PJe (:mod:`juscraper.courts._pje_api`).
"""
from .base import TRFConsultaScraper

__all__ = ["TRFConsultaScraper"]
