"""Integration tests for the TJAL CJSG scraper."""
import pytest

from juscraper.courts.tjal.client import TJALScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAL(CJSGComumEsaj):
    """Tests for TJAL cjsg (jurisprudence)."""

    raspador = TJALScraper
    colunas_minimas = ("ementa", "processo")
    comarca = (2, "Agua Branca")
