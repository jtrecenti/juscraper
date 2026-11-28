"""Casos de TRF3 no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.trf3.cjsg_download import PAGE_URL, _check_lista
from juscraper.courts.trf3.download import baixar_recurso_paginado
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave, texto_do_sample, trocar

CASOS = (
    # ``cjsg``: a página seguinte da busca, conferida por ``_check_lista`` em ``buscar``.
    CasoDeConferencia(
        "cjsg: página 2 sem documentos nem o aviso de busca vazia",
        texto_do_sample("trf3", "cjsg/results_normal_page_02.html"),
        trocar("acordao-retorno", "outro-retorno"),
        lambda html: _check_lista(html, PAGE_URL, total_da_busca=1000, pagina=2),
    ),
    # ``cpopg``: o recurso paginado do processo, com o total em ``pageInfo.count``.
    CasoDeConferencia(
        "cpopg: recurso sem pageInfo.count",
        json_do_sample("trf3", "cpopg/normal_documentos_page_0.json"),
        sem_chave("pageInfo", "count"),
        lambda envelope: baixar_recurso_paginado(
            responder(envelope), "https://pje1g.trf3.jus.br/", "1", "documentos"
        ),
    ),
)
