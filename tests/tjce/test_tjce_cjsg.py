"""Integration tests for the TJCE CJSG scraper."""
import pytest

from juscraper.courts.tjce.client import TJCEScraper
from tests._cjsg_integracao import AcordaoPorCodigoEsaj, CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJCE(CJSGComumEsaj, AcordaoPorCodigoEsaj):
    """Tests for TJCE cjsg (jurisprudence)."""

    raspador = TJCEScraper
    colunas_minimas = ("ementa", "processo")
    comarcas = ((2, "Aracati"), (1, "Acopiara"))
    relatores = (("880-1070", "LISETE DE SOUSA GADELHA"), ("39-1473", "WASHINGTON LUIS BEZERRA DE ARAUJO"))
    juiz_prolator = ("1182", "EPITACIO QUEZADO CRUZ JUNIOR")
