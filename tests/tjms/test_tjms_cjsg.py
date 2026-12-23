"""Integration tests for the TJMS CJSG scraper."""
import pytest

from juscraper.courts.tjms.client import TJMSScraper
from tests._cjsg_integracao import AcordaoPorCodigoEsaj, CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJMS(CJSGComumEsaj, AcordaoPorCodigoEsaj):
    """Tests for TJMS cjsg (jurisprudence)."""

    raspador = TJMSScraper
    colunas_minimas = ("ementa", "processo")
    comarcas = ((2, "Dourados"), (8, "Corumbá"))
    relatores = (("72", "Des. Odemilson Roberto Castro Fassa"), ("21292-213", "Juiz Fábio Possik Salamene"))
    juiz_prolator = ("10672", "Juliano Duailibi Baungart")
    assuntos = (("11811", "Práticas Abusivas"), ("4703", "Defeito, nulidade ou anulação"))
    orgaos = (("0-4", "3ª Câmara Cível"), ("0-2", "1ª Câmara Cível"))
