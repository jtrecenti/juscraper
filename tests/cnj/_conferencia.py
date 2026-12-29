"""Casos do CNJ no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from typing import Any

import juscraper as jus
from juscraper.aggregators.cnj.atos_download import contagem
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, responder, texto_do_sample

_PAGINA_1 = texto_do_sample("cnj", "listar_atos/results_normal_page_01.html")


def _listar(*respostas: Any, paginas: list[int]) -> object:
    scraper = jus.scraper("cnj", sleep_time=0)
    # As respostas do caso no lugar da rede: o ``listar_atos`` não recebe ``request_fn``.
    scraper._request_with_retry = responder(*respostas)  # type: ignore[method-assign]  # noqa: SLF001 - ver acima
    return scraper.listar_atos(ano=2009, paginas=paginas)


CASOS = (
    CasoDeConferencia(
        "sem a tabela dos atos",
        _PAGINA_1,
        mutacao_que_troca('<table class="table">', '<table class="outra">'),
        contagem,
    ),
    CasoDeConferencia(
        "página 2 sem a tabela dos atos",
        texto_do_sample("cnj", "listar_atos/results_normal_page_02.html"),
        mutacao_que_troca('<table class="table">', '<table class="outra">'),
        lambda pagina_2: _listar(_PAGINA_1(), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "página 1 com um ato a menos que os 10 por página",
        _PAGINA_1,
        lambda pagina: pagina[: pagina.rindex("<tr>")] + pagina[pagina.index("</tbody>"):],
        lambda pagina_1: _listar(pagina_1, paginas=[1]),
        pagina_cheia=True,
    ),
)
