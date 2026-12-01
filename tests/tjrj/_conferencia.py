"""Casos de TJRJ no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from unittest import mock

from juscraper.courts.tjrj import download
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import CasoDeConferencia, json_do_sample, lista_vazia, responder, sem_chave, um_item_a_menos


def _baixar(*respostas, paginas):
    """O XHR de resultados com ``responder``; o formulário que registra a busca fica de fora."""
    with mock.patch.object(download, "_init_session", return_value="0"):
        return download.cjsg_download(
            "dano moral",
            selecao_de_paginas(paginas),
            request_fn=responder(*respostas),
            ano_inicio=None,
            ano_fim=None,
            competencia=None,
            origem="1",
            tipo_acordao=True,
            tipo_monocratica=True,
            magistrado_codigo=None,
            orgao_codigo=None,
            sleep_time=0,
        )


_PAGINA_1 = json_do_sample("tjrj", "cjsg/xhr_page_01.json")

CASOS = (
    CasoDeConferencia("sem d.TotalDocs", _PAGINA_1, sem_chave("d", "TotalDocs"), lambda r: _baixar(r, paginas=[1])),
    CasoDeConferencia(
        "página 2 sem d.DocumentosConsulta",
        json_do_sample("tjrj", "cjsg/xhr_page_02.json"),
        sem_chave("d", "DocumentosConsulta"),
        lambda r: _baixar(_PAGINA_1(), r, paginas=[1, 2]),
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com TotalDocs 2 e DocumentosConsulta vazia",
        json_do_sample("tjrj", "cjsg/xhr_single_page.json"),
        lista_vazia("d", "DocumentosConsulta"),
        lambda r: _baixar(r, paginas=None),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 10 por página",
        _PAGINA_1,
        um_item_a_menos("d", "DocumentosConsulta"),
        lambda r: _baixar(r, paginas=[1]),
        pagina_cheia=True,
    ),
)
