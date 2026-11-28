"""Casos de TJCE no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from tests._conferencia import CasoDeConferencia, texto_do_sample, trocar
from tests._esaj.conferencia import cjsg_n_pags_do_tribunal, sem_input_de_total

CASOS = (
    CasoDeConferencia(
        "cjsg: sem o input de total, o resumo de resultados e o aviso de busca vazia",
        texto_do_sample("tjce", "cjsg/results_normal_page_01.html"),
        lambda html: sem_input_de_total(trocar("Resultados", "Itens")(html)),
        cjsg_n_pags_do_tribunal("tjce"),
    ),
    CasoDeConferencia(
        "cjsg: página fora do tamanho de página do tribunal (20 por página)",
        texto_do_sample("tjce", "cjsg/results_normal_page_01.html"),
        trocar('class="fundocinza1"', 'class="outraLinha"'),
        cjsg_n_pags_do_tribunal("tjce"),
    ),
)
