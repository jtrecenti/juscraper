"""Integration tests for the TJRO scraper."""
import pytest

from juscraper.courts.tjro.client import TJROScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJRO(CJSGComum):
    """Tests for cjsg of TJRO."""

    raspador = TJROScraper
    colunas_minimas = ("processo", "ementa", "relator")
