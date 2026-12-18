"""Integration tests for the TJAM CJSG scraper."""
import pytest

from juscraper.courts.tjam.client import TJAMScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAM(CJSGComumEsaj):
    """Tests for TJAM cjsg (jurisprudence)."""

    raspador = TJAMScraper
    colunas_minimas = ("ementa", "processo")
    comarcas = ((1, "Manaus"), (30, "Manacapuru"))
    relatores = (("21348", "Délcio Luís Santos"), ("131", "Yedo Simões de Oliveira"))
    juiz_prolator = ("10718", "Etelvina Lobo Braga")
