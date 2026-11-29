"""Integration tests for the TJPB scraper."""
import pytest

from juscraper.courts.tjpb.client import TJPBScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPB(CJSGComum):
    """Tests for cjsg of TJPB."""

    raspador = TJPBScraper
    colunas_minimas = ("processo", "ementa")
