"""Integration tests for the TJSC scraper."""
import pytest

from juscraper.courts.tjsc.client import TJSCScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJSC(CJSGComum):
    """Tests for cjsg of TJSC."""

    raspador = TJSCScraper
    colunas_minimas = ("processo", "ementa", "relator")
