"""Casos de TJGO no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjgo.download import cjsg_download
from juscraper.courts.tjgo.schemas import InputCJSGTJGO
from tests._conferencia import CasoDeConferencia, bytes_do_sample, responder, trocar, trocar_o_ultimo


def _baixar(pagina_1, paginas=(1,)):
    """A busca abre na página 1; o primeiro pedido é o GET do formulário."""
    return cjsg_download(
        InputCJSGTJGO(pesquisa="dano moral", paginas=None if paginas is None else list(paginas)),
        request_fn=responder("", pagina_1),
        sleep_time=0,
    )


CASOS = (
    # Do #809: resultados sem a contagem do ``legend`` são markup novo, não página única.
    CasoDeConferencia(
        "sem a contagem do legend",
        bytes_do_sample("tjgo", "cjsg/results_normal_page_01.html"),
        trocar(b'class="formLocalizarLegenda"', b'class="outra-classe"'),
        _baixar,
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com 1 resultado no legend e sem resultados",
        bytes_do_sample("tjgo", "cjsg/single_page.html"),
        trocar(b'<div class="search-result"', b'<div class="outro-resultado"'),
        lambda html: _baixar(html, paginas=None),
    ),
    CasoDeConferencia(
        "página 1 com um resultado a menos que os 10 por página",
        bytes_do_sample("tjgo", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo(b'<div class="search-result"', b'<div class="outro-resultado"'),
        _baixar,
        pagina_cheia=True,
    ),
)
