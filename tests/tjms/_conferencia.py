"""Casos de TJMS no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts._esaj.cjpg_parse import cjpg_n_pags
from tests._conferencia import CasoDeConferencia, texto_do_sample, trocar
from tests._esaj.conferencia import cjsg_n_pags_do_tribunal, sem_input_de_total

CASOS = (
    CasoDeConferencia(
        "cjsg: sem o input de total, o resumo de resultados e o aviso de busca vazia",
        texto_do_sample("tjms", "cjsg/results_normal_page_01.html"),
        lambda html: sem_input_de_total(trocar("Resultados", "Itens")(html)),
        cjsg_n_pags_do_tribunal("tjms"),
    ),
    CasoDeConferencia(
        "cjsg: página fora do tamanho de página do tribunal (100 por página)",
        texto_do_sample("tjms", "cjsg/results_normal_page_01.html"),
        trocar('class="fundocinza1"', 'class="outraLinha"'),
        cjsg_n_pags_do_tribunal("tjms"),
    ),
    CasoDeConferencia(
        "cjpg: sem o resumo de resultados nem o aviso de busca vazia",
        texto_do_sample("tjms", "cjpg/results_normal_page_01.html"),
        trocar("Resultados", "Itens"),
        lambda html: cjpg_n_pags(html, tribunal="TJMS"),
    ),
)
