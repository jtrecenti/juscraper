"""Integration tests for the TJAM CJSG scraper."""
import pytest

from juscraper.courts.tjam.client import TJAMScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAM(CJSGComumEsaj):
    """Tests for TJAM cjsg (jurisprudence)."""

    raspador = TJAMScraper
    colunas_minimas = ("ementa", "processo")
    comarca = (1, "Manaus")
