"""O total da busca do TJSC, lido na página ("N documentos encontrados")."""
from __future__ import annotations

import pytest

from juscraper.courts._eproc.busca import Pagina, total_da_busca
from tests._helpers import load_sample


@pytest.mark.parametrize(
    ("sample", "total"),
    [
        ("results_normal_page_01.html", 231089),
        ("single_page.html", 9),
        ("no_results.html", 0),
        # A página 2 (AJAX) de uma busca de uma página só (27/11/2026).
        ("pagina_alem_do_total.html", 9),
    ],
)
def test_total_da_busca(sample, total):
    assert total_da_busca(Pagina.ler(load_sample("tjsc", f"cjsg/{sample}", encoding="latin-1"))) == total


def test_total_nao_depende_da_classe_do_h2():
    assert total_da_busca(Pagina.ler('<div><h2 class="qualquer-classe">75 documentos encontrados</h2></div>')) == 75


def test_sem_contagem_nao_ha_total():
    """Markup novo não vira zero nem uma página; que a busca levanta com ele está em ``_conferencia.py``."""
    html = load_sample("tjsc", "cjsg/results_normal_page_01.html", encoding="latin-1")
    assert total_da_busca(Pagina.ler(html.replace("documentos encontrados", "documentos"))) is None
