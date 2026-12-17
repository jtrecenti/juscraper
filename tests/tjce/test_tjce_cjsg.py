"""Integration tests for the TJCE CJSG scraper."""
import pytest

from juscraper.courts.tjce.client import TJCEScraper
from tests._cjsg_integracao import AcordaoPorCodigoEsaj, CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJCE(CJSGComumEsaj, AcordaoPorCodigoEsaj):
    """Tests for TJCE cjsg (jurisprudence)."""

    raspador = TJCEScraper
    colunas_minimas = ("ementa", "processo")
    comarca = (3, "Baturité")
