"""Testes unitarios da extracao de contagem TJSC via util compartilhado (refs #87)."""
from __future__ import annotations

import pytest

from juscraper.courts.tjsc.download import RESULTS_PER_PAGE, _contagem
from juscraper.utils.pagination import Contagem
from tests._helpers import load_sample


def _sample(name: str) -> str:
    return load_sample("tjsc", f"cjsg/{name}", encoding="latin-1")


def test_contagem_results_normal():
    html = _sample("results_normal_page_01.html")
    total_docs = 231089
    expected = max(1, (total_docs + RESULTS_PER_PAGE - 1) // RESULTS_PER_PAGE)
    assert _contagem(html).n_pags == expected


def test_contagem_single_page():
    html = _sample("single_page.html")
    assert _contagem(html).n_pags == 1


def test_contagem_no_results_returns_one():
    html = _sample("no_results.html")
    assert _contagem(html).n_pags == 1


def test_contagem_pagina_alem_do_total_traz_o_total_da_busca():
    """A página 2 (AJAX) de uma busca de uma página só traz "9 documentos encontrados" (27/11/2026)."""
    esperada = Contagem(n_pags=1, n_resultados=9, resultados_por_pagina=10)
    assert _contagem(_sample("pagina_alem_do_total.html")) == esperada


def test_contagem_resilient_to_h2_class_change():
    html = '<div><h2 class="qualquer-classe">75 documentos encontrados</h2></div>'
    assert _contagem(html).n_pags == max(
        1, (75 + RESULTS_PER_PAGE - 1) // RESULTS_PER_PAGE
    )


def test_sem_contagem_levanta():
    """HTML derivado do sample real sem "N documentos encontrados": markup novo, não 1 página."""
    html = _sample("results_normal_page_01.html")
    sem_contagem = html.replace("documentos encontrados", "documentos")
    assert sem_contagem != html
    with pytest.raises(ValueError, match="TJSC: a página lida não traz a contagem"):
        _contagem(sem_contagem)
