"""Integration tests for the TJAL CJSG scraper."""
import pytest

from juscraper.courts.tjal.client import TJALScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAL(CJSGComumEsaj):
    """Tests for TJAL cjsg (jurisprudence)."""

    raspador = TJALScraper
    colunas_minimas = ("ementa", "processo")
    comarcas = ((3, "Anadia"), (58, "Arapiraca"))
    relatores = (("11430", "Des. Paulo Zacarias da Silva"), ("88", "Des. Tutmés Airan de Albuquerque Melo"))
    juiz_prolator = ("3194", "Yulli Roter Maia")
