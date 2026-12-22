"""Casos de TJPI no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpi.download import _contagem, cjsg_download_manager
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, responder, texto_do_sample, trocar_o_ultimo

CASOS = (
    CasoDeConferencia(
        "sem a contagem \"Exibindo ... jurisprudência(s)\"",
        texto_do_sample("tjpi", "cjsg/results_normal_page_01.html"),
        mutacao_que_troca("Exibindo", "Mostrando"),
        _contagem,
    ),
    CasoDeConferencia(
        "página 2 sem jurisprudências",
        texto_do_sample("tjpi", "cjsg/results_normal_page_02.html"),
        mutacao_que_troca('data-controller="clipboard reveal"', 'data-controller="outro"'),
        lambda pagina_2: cjsg_download_manager(
            InputCJSGTJPI(pesquisa="dano moral", paginas=[1, 2]),
            request_fn=responder(texto_do_sample("tjpi", "cjsg/results_normal_page_01.html")(), pagina_2),
            sleep_time=0,
        ),
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com \"Exibindo 5 jurisprudência(s)\" e sem jurisprudências",
        texto_do_sample("tjpi", "cjsg/single_page.html"),
        mutacao_que_troca('data-controller="clipboard reveal"', 'data-controller="outro"'),
        lambda html: cjsg_download_manager(
            InputCJSGTJPI(pesquisa="dano moral"), request_fn=responder(html), sleep_time=0
        ),
    ),
    CasoDeConferencia(
        "página 1 com uma jurisprudência a menos que as 25 por página",
        texto_do_sample("tjpi", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo('data-controller="clipboard reveal"', 'data-controller="outro"'),
        lambda pagina_1: cjsg_download_manager(
            InputCJSGTJPI(pesquisa="dano moral", paginas=[1]), request_fn=responder(pagina_1), sleep_time=0
        ),
        pagina_cheia=True,
    ),
)
