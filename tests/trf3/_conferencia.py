"""Casos de TRF3 no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts._pje_api.download import baixar_recurso_paginado
from juscraper.courts.trf3.cjsg_download import PAGE_URL, _check_lista, build_cjsg_session, cjsg_download_manager
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3
from juscraper.courts.trf3.client import APLICACAO_1G
from tests._conferencia import (
    CasoDeConferencia,
    json_do_sample,
    mutacao_que_troca,
    responder,
    sem_chave,
    texto_do_sample,
    trocar_o_ultimo,
    um_item_a_menos,
)
from tests.trf3._cjsg_mock import TAMANHO_DOS_SAMPLES


def _movimentacoes(pagina: int):
    """Leitor da página (0-based) das movimentações do processo paginado: 70 em páginas de 15."""
    return json_do_sample("trf3", f"cpopg/paginado_movimentacoes_page_{pagina}.json")


CASOS = (
    # ``cjsg``: a página seguinte da busca, conferida por ``_check_lista`` em ``buscar``.
    CasoDeConferencia(
        "cjsg: página 2 sem documentos nem o aviso de busca vazia",
        texto_do_sample("trf3", "cjsg/results_normal_page_02.html"),
        mutacao_que_troca("acordao-retorno", "outro-retorno"),
        lambda html: _check_lista(html, PAGE_URL, pagina=2),
    ),
    # ``cpopg``: o recurso paginado do processo, com o total em ``pageInfo.count``.
    CasoDeConferencia(
        "cpopg: recurso sem pageInfo.count",
        json_do_sample("trf3", "cpopg/normal_documentos_page_0.json"),
        sem_chave("pageInfo", "count"),
        lambda envelope: baixar_recurso_paginado(
            responder(envelope), APLICACAO_1G, "1", "documentos"
        ),
    ),
    CasoDeConferencia(
        "cjsg: página 1 com um documento a menos que os 10 por página",
        texto_do_sample("trf3", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo('<li class="acordao-retorno"', '<li class="outro-retorno"'),
        lambda html: cjsg_download_manager(
            InputCJSGTRF3(pesquisa="medicamento", paginas=[1], tamanho_pagina=TAMANHO_DOS_SAMPLES),
            request_fn=responder("", html),
            session=build_cjsg_session(),
            sleep_time=0,
        ),
        pagina_cheia=True,
    ),
    CasoDeConferencia(
        "cpopg: página 1 das movimentações com uma a menos que o size 15 do pageInfo",
        json_do_sample("trf3", "cpopg/paginado_movimentacoes_page_0.json"),
        um_item_a_menos("result"),
        lambda envelope: baixar_recurso_paginado(
            responder(envelope, *(_movimentacoes(pagina)() for pagina in range(1, 5))),
            APLICACAO_1G,
            "1",
            "movimentacoes",
        ),
        pagina_cheia=True,
    ),
)
