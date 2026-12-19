"""Helpers compartilhados pelos contratos cjsg do TJPR.

A ``home`` GET é idêntica em ``test_cjsg_contract.py``,
``test_cjsg_filters_contract.py`` e ``test_cjsg_corte_idh_contract.py``;
promovida para evitar drift, como ``add_search_page`` (sample fixo + matcher
do corpo) e ``add_ementa_completa``, comuns aos dois contratos de resultado.
``test_cjsg_filters_contract.py`` mantém seu POST local, de assinatura
diferente (sample dinâmico + matcher de página).
"""
from __future__ import annotations

from urllib.parse import parse_qs

import responses

from juscraper.courts.tjpr.download import BASE_URL, SEARCH_URL, VISUALIZAR_URL, build_cjsg_form_body
from juscraper.courts.tjpr.schemas import InputCJSGTJPR
from tests._helpers import load_sample, query_param_subset_matcher

__all__ = ["SEARCH_URL", "add_ementa_completa", "add_home", "add_search_page", "formulario_matcher"]


def add_home() -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpr", "cjsg/home.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
    )


def add_search_page(pesquisa: str, pagina: int, sample_path: str) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpr", sample_path),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[
            query_param_subset_matcher({"actionType": "pesquisar"}),
            formulario_matcher(
                build_cjsg_form_body(InputCJSGTJPR(pesquisa=pesquisa), page=pagina),
            ),
        ],
    )


def add_ementa_completa() -> None:
    """Resposta única para todo GET ``visualizarDecisao.do?actionType=exibirTextoCompleto``.

    Resposta real do id 2100000037600201 (primeira linha truncada de
    ``results_normal_page_01.html``, busca "dano moral"), reaproveitada para
    todos os ids. Traz o destaque no meio da palavra:
    ``<span class='high'>DANO</span>S MORAIS``.
    """
    responses.add(
        responses.GET,
        VISUALIZAR_URL,
        body=load_sample("tjpr", "cjsg/ementa_completa.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[query_param_subset_matcher({"actionType": "exibirTextoCompleto"})],
    )


def formulario_matcher(esperado: dict[str, str]):
    """Confere o formulário do POST como o portal o lê: corpo em ISO-8859-1.

    Substitui ``urlencoded_params_matcher(allow_blank=True)``, que lê o corpo
    em UTF-8. Um corpo ``str`` (codificado em UTF-8 pelo ``requests``) reprova,
    como o termo com acento que o portal recebe errado.
    """
    def matcher(request):
        corpo = request.body
        if not isinstance(corpo, bytes):
            return False, "corpo enviado como str (UTF-8), e o portal lê ISO-8859-1"
        # O corpo é ASCII (``%ED``); o ``encoding`` diz ao ``parse_qs`` como ler os ``%XX``.
        formulario = parse_qs(corpo.decode("ascii"), keep_blank_values=True, encoding="latin-1")
        recebido = {k: v[0] for k, v in formulario.items()}
        if recebido != esperado:
            return False, f"formulário diferente: {recebido!r} != {esperado!r}"
        return True, ""
    return matcher
