"""Casos de TJSC no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjsc.download import _get_total_pages, cjsg_download_manager
from tests._conferencia import CasoDeConferencia, bytes_do_sample, responder, trocar

_PAGINA_1 = "cjsg/results_normal_page_01.html"

CASOS = (
    # Do #809: sem "N documentos encontrados", a página não vira página única.
    CasoDeConferencia(
        "sem \"N documentos encontrados\"",
        bytes_do_sample("tjsc", _PAGINA_1),
        trocar(b"documentos encontrados", b"documentos"),
        lambda html: _get_total_pages(html.decode("latin-1")),
    ),
    CasoDeConferencia(
        "página 2 sem documentos",
        bytes_do_sample("tjsc", "cjsg/results_normal_page_02.html"),
        trocar(b"resultadoItem", b"outroItem"),
        lambda pagina_2: cjsg_download_manager(
            "dano moral", [1, 2], request_fn=responder(bytes_do_sample("tjsc", _PAGINA_1)(), pagina_2), sleep_time=0
        ),
    ),
)
