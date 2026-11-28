"""Casos de TRF3 no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.trf3.cjsg_download import PAGE_URL, _check_lista
from tests._conferencia import CasoDeConferencia, texto_do_sample, trocar

CASOS = (
    # ``cjsg``: a página seguinte da busca, conferida por ``_check_lista`` em ``buscar``.
    CasoDeConferencia(
        "cjsg: página 2 sem documentos nem o aviso de busca vazia",
        texto_do_sample("trf3", "cjsg/results_normal_page_02.html"),
        trocar("acordao-retorno", "outro-retorno"),
        lambda html: _check_lista(html, PAGE_URL, total_da_busca=1000, pagina=2),
    ),
)
