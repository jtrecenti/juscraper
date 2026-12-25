"""Helpers compartilhados pelos contratos cjsg do TJPR.

A ``home`` GET, a busca (``add_search_page``, com o matcher do corpo) e as
ementas completas (``add_ementa_completa``) são as mesmas em todos os contratos.
"""
from __future__ import annotations

import itertools
from typing import Any
from urllib.parse import urlencode

import responses
from responses.matchers import body_matcher

from juscraper.courts.tjpr.download import BASE_URL, SEARCH_URL, VISUALIZAR_URL, build_cjsg_form_body
from juscraper.courts.tjpr.inteiro_teor import SELECIONADAS_URL
from juscraper.courts.tjpr.schemas import InputCJSGTJPR
from tests._helpers import load_sample, query_param_subset_matcher
from tests.tjpr._inteiro_teor_contract import add_selecionadas, ids_pedidos, pagina_das_selecionadas

__all__ = ["SEARCH_URL", "add_busca_que_falha_na_pagina_2", "add_ementa_completa", "add_home", "add_search_page"]


def add_home() -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpr", "cjsg/home.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
    )


def add_search_page(
    pesquisa: str,
    pagina: int,
    sample_path: str = "",
    *,
    body: str | BaseException = "",
    status: int = 200,
    **filtros: Any,
) -> None:
    """POST da busca da ``pagina``, respondido com o sample ou, sem ele, com ``body`` (texto ou exceção)."""
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpr", sample_path) if sample_path else body,
        status=status,
        content_type="text/html; charset=UTF-8",
        match=[
            query_param_subset_matcher({"actionType": "pesquisar"}),
            # O corpo inteiro, em ISO-8859-1 como o portal o lê (#1151).
            body_matcher(urlencode(
                build_cjsg_form_body(InputCJSGTJPR.model_validate({"pesquisa": pesquisa, **filtros}), page=pagina),
                encoding="latin-1",
            )),
        ],
    )


def add_ementa_completa(*, cidh: bool = False, selecionadas: bool = True) -> None:
    """As ementas completas: a página das selecionadas (salvo ``selecionadas=False``) e o GET individual.

    O GET ``visualizarDecisao.do?actionType=exibirTextoCompleto`` tem uma resposta
    única, a real do id 2100000037600201 (primeira linha truncada de
    ``results_normal_page_01.html``, busca "dano moral"), reaproveitada para
    todos os ids. Traz o destaque no meio da palavra:
    ``<span class='high'>DANO</span>S MORAIS``. Com ``cidh``, também a do
    ``exibirTextoCompletoCidh``: a do caso 120 (Comunidades Quilombolas de
    Alcântara), reaproveitada para todos os ids.
    """
    if selecionadas:
        add_selecionadas()
    responses.add(
        responses.GET,
        VISUALIZAR_URL,
        body=load_sample("tjpr", "cjsg/ementa_completa.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[query_param_subset_matcher({"actionType": "exibirTextoCompleto"})],
    )
    if cidh:
        responses.add(
            responses.GET,
            VISUALIZAR_URL,
            body=load_sample("tjpr", "cjsg/ementa_completa_cidh.html"),
            status=200,
            content_type="text/html; charset=UTF-8",
            match=[query_param_subset_matcher({"actionType": "exibirTextoCompletoCidh"})],
        )


def add_busca_que_falha_na_pagina_2(status: int, headers: dict[str, str]) -> None:
    """Duas páginas da busca; o pedido das ementas da segunda recebe ``status``."""
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")
    n_pedidos = itertools.count(1)

    def responder(request):
        if next(n_pedidos) == 1:
            return 200, {}, pagina_das_selecionadas(ids_pedidos(request))
        return status, headers, "<html>erro</html>"

    responses.add_callback(responses.POST, SELECIONADAS_URL, responder, content_type="text/html; charset=UTF-8")


def corpo_da_busca(**campos: str) -> dict[str, str]:
    """Os 34 campos do formulário de busca do cjsg, literais: a página 1, só pelo termo ``"dano moral"``.

    ``campos`` troca os que o teste muda. Os matchers de :func:`add_search_page` montam o corpo com o próprio
    ``build_cjsg_form_body``; este pina os nomes e os valores do formulário.
    """
    return {
        "usuarioCienteSegredoJustica": "false",
        "segredoJustica": "pesquisar com",
        "id": "",
        "chave": "",
        "dataJulgamentoInicio": "",
        "dataJulgamentoFim": "",
        "dataPublicacaoInicio": "",
        "dataPublicacaoFim": "",
        "processo": "",
        "acordao": "",
        "idComarca": "",
        "idRelator": "",
        "idOrgaoJulgador": "",
        "idClasseProcessual": "",
        "idAssunto": "",
        "pageVoltar": "0",
        "idLocalPesquisa": "1",
        "ambito": "-1",
        "descricaoAssunto": "",
        "descricaoClasseProcessual": "",
        "nomeComarca": "",
        "nomeOrgaoJulgador": "",
        "nomeRelator": "",
        "idTipoDecisaoAcordao": "",
        "idTipoDecisaoMonocratica": "",
        "idTipoDecisaoDuvidaCompetencia": "",
        "criterioPesquisa": "dano moral",
        "pesquisaLivre": "",
        "pageSize": "50",
        "pageNumber": "1",
        "sortColumn": "processo_sDataJulgamento",
        "sortOrder": "DESC",
        "page": "0",
        "iniciar": "Pesquisar",
        **campos,
    }
