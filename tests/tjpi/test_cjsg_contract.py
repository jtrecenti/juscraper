"""Offline contract tests for TJPI cjsg.

TJPI is a GET endpoint with query-string parameters. The page count is
read from the last-page link (``»``) of the ``ul.pagination`` paginator;
``single_page`` has no paginator at all, which is the 1-page path.
"""
import logging
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpi.download import BASE_URL, _contagem, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._helpers import load_sample

CJSG_MIN_COLUMNS = {"processo", "tipo", "classe", "assunto", "data_publicacao", "ementa"}


def _add_page(pesquisa: str, pagina: int, sample_path: str) -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", sample_path),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(InputCJSGTJPI(pesquisa=pesquisa), page=pagina))],
    )


@responses.activate
def test_cjsg_paginas_none_descobre_via_html(mocker):
    r"""``paginas=None`` exercises ``_contagem`` against the HTML.

    The ``single_page`` sample has no ``ul.pagination``, so
    ``_contagem`` returns 1. Only one request must hit the wire.
    """
    mocker.patch("time.sleep")
    _add_page("mandado de seguranca usucapiao extraordinario", 1, "cjsg/single_page.html")

    df = jus.scraper("tjpi").cjsg(
        "mandado de seguranca usucapiao extraordinario", paginas=None,
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0
    assert len(responses.calls) == 1


@responses.activate
def test_cjsg_paginas_none_sem_contagem_levanta(mocker):
    """A first page without the result count cannot tell the total: raise, never estimate.

    The count ("de um total de N jurisprudência(s)") is the source of the
    total; without it, ``paginas=None`` used to download a single page in
    silence. The error comes after the first request and before any other.
    """
    mocker.patch("time.sleep")
    contagem = "de um total de <b>137865</b> jurisprudência(s)"
    html = load_sample("tjpi", "cjsg/results_normal_page_01.html")
    assert html.count(contagem) == 2
    responses.add(
        responses.GET,
        BASE_URL,
        body=html.replace(contagem, ""),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(InputCJSGTJPI(pesquisa="dano moral"), page=1))],
    )

    with pytest.raises(ValueError, match="não traz a contagem"):
        jus.scraper("tjpi").cjsg("dano moral", paginas=None)

    assert len(responses.calls) == 1


@responses.activate
def test_cjsg_paginas_explicitas_sem_contagem_levanta(mocker):
    """Com ``paginas`` explícito, a contagem sai da menor página pedida, e sem ela o download para."""
    mocker.patch("time.sleep")
    contagem = "de um total de <b>137865</b> jurisprudência(s)"
    html = load_sample("tjpi", "cjsg/results_normal_page_02.html")
    assert contagem in html
    responses.add(
        responses.GET,
        BASE_URL,
        body=html.replace(contagem, ""),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(InputCJSGTJPI(pesquisa="dano moral"), page=2))],
    )

    with pytest.raises(ValueError, match="não traz a contagem"):
        jus.scraper("tjpi").cjsg("dano moral", paginas=[3, 2])

    assert len(responses.calls) == 1


def _paginas_pedidas() -> list[int]:
    return [int(parse_qs(urlparse(str(chamada.request.url)).query)["page"][0]) for chamada in responses.calls]


@responses.activate
def test_cjsg_download_alem_do_total_avisa_com_o_total_da_busca(mocker, caplog):
    """A página além do total responde "Sem resultados para:"; o total do aviso sai da página 1."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 10**6, "cjsg/alem_do_total.html")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    total = _contagem(load_sample("tjpi", "cjsg/results_normal_page_01.html")).n_pags

    with caplog.at_level(logging.WARNING, logger="juscraper.tjpi"):
        brutos = jus.scraper("tjpi").cjsg_download("dano moral", paginas=[10**6, 10**6 + 1])

    assert brutos == []
    assert total > 1
    assert caplog.messages == [f"TJPI: páginas 1000000, 1000001 fora do intervalo 1-{total}"]
    assert _paginas_pedidas() == [10**6, 1]


@responses.activate
def test_cjsg_download_pagina_2_de_busca_vazia_avisa_uma_pagina(mocker, caplog):
    """Busca sem resultados: a página 1 também responde "Sem resultados para:", e o total é 1."""
    mocker.patch("time.sleep")
    for pagina in (2, 1):
        _add_page("juscraper_probe_zero_hits_xyzqwe", pagina, "cjsg/no_results.html")

    with caplog.at_level(logging.WARNING, logger="juscraper.tjpi"):
        brutos = jus.scraper("tjpi").cjsg_download("juscraper_probe_zero_hits_xyzqwe", paginas=[2])

    assert brutos == []
    assert caplog.messages == ["TJPI: página 2 fora do intervalo 1-1"]
    assert _paginas_pedidas() == [2, 1]


@responses.activate
def test_cjsg_download_pagina_vazia_dentro_do_total_levanta(mocker):
    """Página 2 sem resultados numa busca cuja página 1 informa várias páginas: a conferência levanta."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 2, "cjsg/alem_do_total.html")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")

    with pytest.raises(PaginaInesperadaError, match="página 2 da busca veio sem jurisprudências"):
        jus.scraper("tjpi").cjsg_download("dano moral", paginas=[2, 3])

    assert _paginas_pedidas() == [2, 1]


def test_cjsg_parse_processo_sai_do_titulo():
    """O CNJ vem do título do resultado: o texto das decisões terminativas nem sempre traz "Processo nº".

    No ``single_page``, 3 das 5 decisões não trazem o rótulo no texto, e ``processo`` saía ``None``.
    """
    df = jus.scraper("tjpi").cjsg_parse([load_sample("tjpi", "cjsg/single_page.html")])

    assert df["processo"].tolist() == [
        "0760057-62.2023.8.18.0000",
        "0750936-73.2024.8.18.0000",
        "0000297-51.2015.8.18.0051",
        "0019084-31.2010.8.18.0140",
        "0760205-44.2021.8.18.0000",
    ]
