"""Integration tests for the TJPI scraper."""
import pytest

from juscraper.courts.tjpi.client import TJPIScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPI(CJSGComum):
    """Tests for cjsg of TJPI."""

    raspador = TJPIScraper
    colunas_minimas = ("processo", "ementa")
