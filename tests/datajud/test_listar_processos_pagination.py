"""Caracteriza a paginação ``search_after`` do DataJud (refs #315)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

import pandas as pd
import pytest
import requests
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.datajud import client as datajud_client
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._helpers import load_sample, relogio_do_intervalo


@pytest.fixture(autouse=True)
def sem_espera(mocker):
    """O intervalo entre as páginas com o relógio parado e sem dormir."""
    relogio_do_intervalo(mocker)


def _page(page: int, *, size: int = 10, include_sort: bool = True, total: int = 1000) -> dict[str, Any]:
    hits = []
    for item in range(size):
        hit: dict[str, Any] = {
            "_source": {
                "numeroProcesso": f"{page:02d}-{item:02d}",
                "pagina_fisica": page,
            },
        }
        if include_sort:
            hit["sort"] = [f"cursor-{page:02d}-{item:02d}"]
        hits.append(hit)
    return {
        "hits": {
            "total": {"value": total, "relation": "eq"},
            "hits": hits,
        },
    }


def _install_pages(monkeypatch, pages: Iterable[dict[str, Any] | None]):
    calls: list[dict[str, Any]] = []
    responses = iter(pages)

    def fake_call(**kwargs):
        calls.append(kwargs)
        resposta = next(responses)
        if resposta is None:
            raise requests.ConnectionError("falha simulada")
        return resposta

    monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)
    return calls


def _assert_cursor_chain(calls: list[dict[str, Any]]) -> None:
    assert "search_after" not in calls[0]["query_payload"]
    for page, call in enumerate(calls[1:], start=1):
        assert call["query_payload"]["search_after"] == [f"cursor-{page:02d}-09"]


def test_range_com_inicio_maior_percorre_prefixo_e_descarta(monkeypatch):
    calls = _install_pages(monkeypatch, [_page(page) for page in range(1, 6)])

    df = jus.scraper("datajud", verbose=0).listar_processos(
        tribunal="TJSP",
        paginas=range(3, 6),
        tamanho_pagina=10,
    )

    assert df["pagina_fisica"].tolist() == [3] * 10 + [4] * 10 + [5] * 10
    assert len(calls) == 5
    _assert_cursor_chain(calls)


def test_range_com_passo_retorna_apenas_paginas_pedidas(monkeypatch):
    calls = _install_pages(monkeypatch, [_page(page) for page in range(1, 6)])
    parsed_pages: list[int] = []
    parse_response = datajud_client.parse_datajud_api_response

    def tracked_parse(response, *, mostrar_movs):
        parsed_pages.append(response["hits"]["hits"][0]["_source"]["pagina_fisica"])
        return parse_response(response, mostrar_movs=mostrar_movs)

    monkeypatch.setattr(datajud_client, "parse_datajud_api_response", tracked_parse)

    df = jus.scraper("datajud", verbose=0).listar_processos(
        tribunal="TJSP",
        paginas=range(3, 6, 2),
        tamanho_pagina=10,
    )

    assert df["pagina_fisica"].tolist() == [3] * 10 + [5] * 10
    assert len(calls) == 5
    assert parsed_pages == [3, 5]
    _assert_cursor_chain(calls)


@pytest.mark.parametrize(
    "paginas",
    [0, -1, [], [0], [-1], range(3, 0, -1)],
)
def test_paginas_invalidas_falham_antes_do_http(monkeypatch, paginas):
    def unexpected_call(**_kwargs):
        raise AssertionError("call_datajud_api não deveria ser chamado")

    monkeypatch.setattr(datajud_client, "call_datajud_api", unexpected_call)

    with pytest.raises(ValidationError, match="paginas"):
        jus.scraper("datajud", verbose=0).listar_processos(
            tribunal="TJSP",
            paginas=paginas,
            tamanho_pagina=10,
        )


def test_lista_esparsa_devolve_so_as_paginas_pedidas(monkeypatch):
    """Como no PDPJ: o cursor percorre de 1 a 5, e só as páginas 3 e 5 voltam."""
    calls = _install_pages(monkeypatch, [_page(page) for page in range(1, 6)])

    df = jus.scraper("datajud", verbose=0).listar_processos(
        tribunal="TJSP",
        paginas=[5, 3, 5],
        tamanho_pagina=10,
    )

    assert df["pagina_fisica"].tolist() == [3] * 10 + [5] * 10
    assert len(calls) == 5


def test_falha_posterior_retorna_resultados_parciais(monkeypatch):
    sample = json.loads(load_sample("datajud", "listar_processos/results_normal_page_01.json"))
    processos_sample = [hit["_source"]["numeroProcesso"] for hit in sample["hits"]["hits"]]
    calls = _install_pages(monkeypatch, [sample, None])

    with pytest.raises(ColetaParcialError, match=r"página 2.*Resultados parciais") as exc_info:
        jus.scraper("datajud", verbose=0).listar_processos(
            tribunal="TJSP",
            paginas=range(1, 4),
            tamanho_pagina=10,
        )

    assert exc_info.value.resultado["numeroProcesso"].tolist() == processos_sample
    assert len(exc_info.value.resultado) == 10
    assert len(exc_info.value.falhas) == 1
    assert len(calls) == 2


def test_pagina_que_repete_a_anterior_levanta_com_as_anteriores(monkeypatch):
    """O cursor que não avança devolve a mesma página (sample real): sem ``paginas``, a coleta não terminaria."""
    sample = json.loads(load_sample("datajud", "listar_processos/results_normal_page_01.json"))
    processos_sample = [hit["_source"]["numeroProcesso"] for hit in sample["hits"]["hits"]]
    calls = _install_pages(monkeypatch, [sample, sample])

    with pytest.raises(ColetaParcialError, match=r"página 2 da busca devolveu o mesmo cursor") as exc_info:
        jus.scraper("datajud", verbose=0).listar_processos(tribunal="TJSP", paginas=[1, 2], tamanho_pagina=10)

    assert isinstance(exc_info.value.__cause__, PaginaInesperadaError)
    assert exc_info.value.resultado["numeroProcesso"].tolist() == processos_sample
    assert len(calls) == 2


def test_lista_de_cnjs_usa_alias_e_filtro_especificos(monkeypatch):
    calls = _install_pages(monkeypatch, [_page(1, size=1, total=1), _page(1, size=1, total=1)])
    cnj_tjac = "00033258820148010001"
    cnj_tjsp = "01234567820238260001"

    df = jus.scraper("datajud", verbose=0).listar_processos(
        numero_processo=[cnj_tjac, cnj_tjsp],
        paginas=1,
        tamanho_pagina=10,
    )

    assert isinstance(df, pd.DataFrame)
    assert [call["alias"] for call in calls] == ["api_publica_tjac", "api_publica_tjsp"]
    filters = [
        call["query_payload"]["query"]["bool"]["must"][0]["terms"]["numeroProcesso"]
        for call in calls
    ]
    assert filters == [[cnj_tjac], [cnj_tjsp]]
