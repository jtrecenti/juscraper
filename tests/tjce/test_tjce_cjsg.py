"""Integration tests for the TJCE CJSG scraper."""
import pytest

from juscraper.courts.tjce.client import TJCEScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJCE(CJSGComumEsaj):
    """Tests for TJCE cjsg (jurisprudence)."""

    raspador = TJCEScraper
    colunas_minimas = ("ementa", "processo")
