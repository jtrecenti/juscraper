"""Casos de TJPR no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpr.download import extract_total_pages
from tests._conferencia import CasoDeConferencia, texto_do_sample, trocar

CASOS = (
    CasoDeConferencia(
        "sem 'registro(s) encontrado(s)'",
        texto_do_sample("tjpr", "cjsg/results_normal_page_01.html"),
        trocar("registro(s) encontrado(s)", "itens na lista"),
        extract_total_pages,
    ),
)
