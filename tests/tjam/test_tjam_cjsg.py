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
    assuntos = (("7768", "Rescisão do contrato e devolução do dinheiro"), ("9047", "Efeitos"))
    orgaos = (("0-22", "Segunda Câmara Cível"), ("0-12", "Primeira Câmara Cível"))
