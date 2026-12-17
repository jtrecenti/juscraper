"""``cposg`` do TJSP contra o eSAJ ao vivo."""
import pytest

from juscraper.courts.tjsp.client import TJSPScraper

pytestmark = pytest.mark.integration


def test_cposg_dois_processos(tjsp: TJSPScraper):
    """Cada processo pedido sai numa linha, com as colunas públicas."""
    results = tjsp.cposg(["00221752420038260344", "10001497120248260346"], method="html")

    assert {"id_original", "processo", "status", "classe", "motivo_falha"} <= set(results.columns)
    assert {"0022175-24.2003.8.26.0344", "1000149-71.2024.8.26.0346"} <= set(results["processo"])
