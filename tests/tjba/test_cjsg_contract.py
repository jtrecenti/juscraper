"""Offline contract tests for TJBA cjsg."""
import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjba.download import FILTER_QUERY
from tests._helpers import load_sample

BASE = "https://jurisprudenciaws.tjba.jus.br/graphql"


def _decisao_filter(
    pesquisa: str,
    *,
    numero_recurso: str | None = None,
    orgaos: list | None = None,
    relatores: list | None = None,
    classe: list | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    segundo_grau: bool = True,
    turmas_recursais: bool = True,
    tipo_acordaos: bool = True,
    ordenado_por: str = "dataPublicacao",
) -> dict:
    filtro = {
        "assunto": pesquisa,
        "orgaos": orgaos or [],
        "relatores": relatores or [],
        # Chave do payload GraphQL fica "classes" (nome no backend). Refs #232.
        "classes": classe or [],
        "dataInicial": f"{data_publicacao_inicio}T03:00:00.000Z"
        if data_publicacao_inicio
        else "1980-02-01T03:00:00.000Z",
        "segundoGrau": segundo_grau,
        "turmasRecursais": turmas_recursais,
        "tipoAcordaos": tipo_acordaos,
        # O servidor ignora o campo; vai sempre como o formulário o manda.
        "tipoDecisoesMonocraticas": True,
        "ordenadoPor": ordenado_por,
    }
    if data_publicacao_fim:
        filtro["dataFinal"] = f"{data_publicacao_fim}T03:00:00.000Z"
    if numero_recurso:
        filtro["numeroRecurso"] = numero_recurso
    return filtro


def _payload(
    pesquisa: str,
    page_number: int,
    *,
    tamanho_pagina: int = 10,
    **filters,
) -> dict:
    return {
        "operationName": "filter",
        "variables": {
            "decisaoFilter": _decisao_filter(pesquisa, **filters),
            "pageNumber": page_number,
            "itemsPerPage": tamanho_pagina,
        },
        "query": FILTER_QUERY,
    }


def _add_page(pesquisa: str, page_number: int, sample_path: str, **kwargs) -> None:
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjba", sample_path),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload(pesquisa, page_number, **kwargs))],
    )


@pytest.mark.parametrize(
    "pagina", [{}, {"data": None}, {"data": {"filter": None}}, {"data": {"filter": {"decisoes": None}}}],
)
def test_parse_de_resposta_graphql_sem_decisoes(pagina):
    tabela = jus.scraper("tjba").cjsg_parse([pagina])
    assert isinstance(tabela, pd.DataFrame)
    assert tabela.empty
