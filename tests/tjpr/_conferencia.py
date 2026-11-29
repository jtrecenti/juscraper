"""Casos de TJPR no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpr.download import cjsg_download, extract_total_pages
from juscraper.courts.tjpr.parse import cjsg_parse
from tests._conferencia import CasoDeConferencia, responder, texto_do_sample, trocar


def _baixar(pagina_1: str) -> object:
    """A busca com ``paginas=None``; o primeiro pedido é o GET da home, que abre a sessão."""
    return cjsg_download(
        "https://portal.invalid/home", "dano moral", None, request_fn=responder("", pagina_1), ler_parcial=cjsg_parse
    )


CASOS = (
    CasoDeConferencia(
        "sem 'registro(s) encontrado(s)'",
        texto_do_sample("tjpr", "cjsg/results_normal_page_01.html"),
        trocar("registro(s) encontrado(s)", "itens na lista"),
        extract_total_pages,
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com \"6 registro(s) encontrado(s)\" e sem linhas",
        texto_do_sample("tjpr", "cjsg/single_page.html"),
        trocar('name="idsSelecionados', 'name="outroCampo'),
        _baixar,
    ),
)
