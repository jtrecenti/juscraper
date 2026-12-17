"""Integration tests for the TJMS CJSG scraper."""
import pytest

from juscraper.courts.tjms.client import TJMSScraper
from tests._cjsg_integracao import AcordaoPorCodigoEsaj, CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJMS(CJSGComumEsaj, AcordaoPorCodigoEsaj):
    """Tests for TJMS cjsg (jurisprudence)."""

    raspador = TJMSScraper
    colunas_minimas = ("ementa", "processo")
    comarca = (3, "Bela Vista")
