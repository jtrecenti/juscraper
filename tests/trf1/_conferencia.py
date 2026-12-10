"""Casos de TRF1 no gate de comportamento da conferência de páginas (``tests/_conferencia.py``).

O TRF1 usa a API JSON da consulta pública (família ``_pje_api``) nos dois
graus: cada recurso paginado do processo traz o total em ``pageInfo.count``.
Os casos do ``cposg`` usam os samples do 2º grau e a instalação dele. Os casos do portal
JSF antigo, cujos samples seguem em ``tests/trf1/samples/cpopg/*.html``, são os
da família ``_trf`` e estão em ``tests/trf5/_conferencia.py``.
"""
from __future__ import annotations

from juscraper.courts._pje_api.download import baixar_recurso_paginado
from juscraper.courts.trf1.client import APLICACAO_1G, APLICACAO_2G
from tests._conferencia import CasoDeConferencia, json_do_sample, responder, sem_chave, um_item_a_menos


def _movimentacoes(pagina: int, amostra: str = "cpopg/paginado"):
    """Leitor da página (0-based) das movimentações de um processo paginado.

    Por padrão o ``paginado`` do ``cpopg``, com 55 em páginas de 15; o
    ``cposg/normal`` tem 34.
    """
    return json_do_sample("trf1", f"{amostra}_movimentacoes_page_{pagina}.json")


CASOS = (
    CasoDeConferencia(
        "cpopg: recurso sem pageInfo.count",
        json_do_sample("trf1", "cpopg/normal_documentos_page_0.json"),
        sem_chave("pageInfo", "count"),
        lambda envelope: baixar_recurso_paginado(responder(envelope), APLICACAO_1G, "1", "documentos"),
    ),
    CasoDeConferencia(
        "cpopg: página 1 das movimentações com uma a menos que o size 15 do pageInfo",
        json_do_sample("trf1", "cpopg/paginado_movimentacoes_page_0.json"),
        um_item_a_menos("result"),
        lambda envelope: baixar_recurso_paginado(
            responder(envelope, *(_movimentacoes(pagina)() for pagina in range(1, 4))),
            APLICACAO_1G,
            "1",
            "movimentacoes",
        ),
        pagina_cheia=True,
    ),
    CasoDeConferencia(
        "cposg: recurso sem pageInfo.count",
        json_do_sample("trf1", "cposg/pagina_unica_movimentacoes_page_0.json"),
        sem_chave("pageInfo", "count"),
        lambda envelope: baixar_recurso_paginado(responder(envelope), APLICACAO_2G, "1", "movimentacoes"),
    ),
    CasoDeConferencia(
        "cposg: página 1 das movimentações com uma a menos que o size 15 do pageInfo",
        json_do_sample("trf1", "cposg/normal_movimentacoes_page_0.json"),
        um_item_a_menos("result"),
        lambda envelope: baixar_recurso_paginado(
            responder(envelope, *(_movimentacoes(pagina, "cposg/normal")() for pagina in range(1, 3))),
            APLICACAO_2G,
            "1",
            "movimentacoes",
        ),
        pagina_cheia=True,
    ),
)
