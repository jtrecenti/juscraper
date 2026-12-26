"""Casos de TJSC no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjsc.download import cjsg_download_manager
from juscraper.courts.tjsc.schemas import InputCJSGTJSC
from tests._conferencia import CasoDeConferencia, bytes_do_sample, mutacao_que_troca, responder, trocar_o_ultimo

_PAGINA_1 = "cjsg/results_normal_page_01.html"

CASOS = (
    # Do #809: sem "N documentos encontrados", a página não vira página única.
    CasoDeConferencia(
        "sem \"N documentos encontrados\"",
        bytes_do_sample("tjsc", _PAGINA_1),
        mutacao_que_troca(b"documentos encontrados", b"documentos"),
        lambda html: cjsg_download_manager(
            InputCJSGTJSC(pesquisa="dano moral", paginas=[1]), request_fn=responder(html), sleep_time=0
        ),
    ),
    CasoDeConferencia(
        "página 2 sem documentos",
        bytes_do_sample("tjsc", "cjsg/results_normal_page_02.html"),
        mutacao_que_troca(b"resultadoItem", b"outroItem"),
        lambda pagina_2: cjsg_download_manager(
            InputCJSGTJSC(pesquisa="dano moral", paginas=[1, 2]),
            request_fn=responder(bytes_do_sample("tjsc", _PAGINA_1)(), pagina_2),
            sleep_time=0,
        ),
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com \"9 documentos encontrados\" e sem documentos",
        bytes_do_sample("tjsc", "cjsg/single_page.html"),
        mutacao_que_troca(b"resultadoItem", b"outroItem"),
        lambda html: cjsg_download_manager(
            InputCJSGTJSC(pesquisa="dano moral"), request_fn=responder(html), sleep_time=0
        ),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 10 por página",
        bytes_do_sample("tjsc", _PAGINA_1),
        trocar_o_ultimo(b"resultadoItem", b"outroItem"),
        lambda pagina_1: cjsg_download_manager(
            InputCJSGTJSC(pesquisa="dano moral", paginas=[1]), request_fn=responder(pagina_1), sleep_time=0
        ),
        pagina_cheia=True,
    ),
)
