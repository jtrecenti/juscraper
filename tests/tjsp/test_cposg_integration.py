"""``cposg`` do TJSP, e o ``vinculos`` no 2º grau, contra o eSAJ ao vivo."""
import pytest

from juscraper.courts.tjsp.client import TJSPScraper

pytestmark = pytest.mark.integration


def test_cposg_dois_processos(tjsp: TJSPScraper):
    """Cada processo pedido sai numa linha, com as colunas públicas."""
    results = tjsp.cposg(["00221752420038260344", "10001497120248260346"])

    assert {"id_original", "processo", "status", "classe", "motivo_falha"} <= set(results.columns)
    assert {"0022175-24.2003.8.26.0344", "1000149-71.2024.8.26.0346"} <= set(results["processo"])


def test_vinculos_do_principal_ao_agravo_e_de_volta(tjsp: TJSPScraper):
    """O principal traz os dois agravos, de CNJ próprio, e o agravo volta ao principal."""
    principal, agravos = "0016674-44.2023.8.26.0100", {"2312830-85.2023.8.26.0000", "2029923-66.2025.8.26.0000"}

    vinculos = tjsp.vinculos([principal, min(agravos)])

    do_cposg = vinculos[vinculos["fonte"] == "cposg"][["id_cnj", "sentido", "processo_vinculado"]].values.tolist()
    assert all([principal, "derivado", agravo] in do_cposg for agravo in agravos)
    assert [min(agravos), "principal", principal] in do_cposg
