"""Offline contract tests for TJRR cjsg.

TJRR's flow runs entirely against ``/index.xhtml`` (JSF/PrimeFaces) and
distinguishes requests by HTTP method and body shape:

1. ``GET /index.xhtml`` — extracts ``ViewState`` and the dynamic JSF
   component IDs (``menuinicial:j_idtNNN``) the scraper needs to build
   the form body.
2. ``POST /index.xhtml`` form-urlencoded — initial search (page 1
   inline). Body carries every form default plus ``pesquisa``,
   ``ViewState``, dates, ``orgao_julgador`` list.
3. ``POST /index.xhtml`` partial-response — pagination via
   ``javax.faces.partial.ajax=true``. Response is XML with the result
   HTML wrapped inside a ``<![CDATA[...]]>`` block of the table's
   ``<update>``; the scraper extracts it with ``_extract_cdata``.

Because the same URL serves three request kinds, the contract uses
``OrderedRegistry`` so each ``responses.add`` call matches the next
request in sequence.
"""
from __future__ import annotations

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjrr.download import _extract_cdata
from tests._helpers import load_sample, urlencoded_body_subset_matcher
from tests.tjrr._helpers import INDEX_URL, add_get_initial, add_page_2_ajax, get_datatable_id, get_pesquisa_field_name

CJSG_MIN_COLUMNS = {
    "processo", "classe", "relator", "orgao_julgador",
    "data_julgamento", "data_publicacao", "ementa",
}


def _add_post_initial(sample_path: str):
    """Initial form POST that returns the first page inline as HTML."""
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", sample_path),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[urlencoded_body_subset_matcher({
            "menuinicial": "menuinicial",
        })],
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_typical_com_paginacao(mocker):
    """Page 2 brings *new* processos, not a re-fetch of page 1 (issue #287).

    Mirrors the live integration assertion offline: ``df_p1`` (GET + POST
    inicial) vs ``df_p2`` (GET + POST inicial + POST AJAX). The set
    difference pins the cursor actually advancing — a plain ``len`` check
    would pass even if page 2 merely repeated page 1 (the layer-2 bug).
    """
    mocker.patch("time.sleep")
    # df_p1: GET + POST inicial. df_p2: GET + POST inicial + POST AJAX de
    # cada tabela.
    add_get_initial()
    _add_post_initial("cjsg/step_02_search.html")
    add_get_initial()
    _add_post_initial("cjsg/step_02_search.html")
    add_page_2_ajax()

    df_p1 = jus.scraper("tjrr").cjsg("dano moral", paginas=1)
    df_p2 = jus.scraper("tjrr").cjsg("dano moral", paginas=range(1, 3))

    assert isinstance(df_p2, pd.DataFrame)
    assert set(df_p2.columns) >= CJSG_MIN_COLUMNS
    assert df_p2["processo"].notna().all(), "processo nulo em alguma linha"
    assert (df_p2["processo"].astype(str).str.len() > 0).mean() >= 0.5, (
        "mais da metade dos processos vazios — parser provavelmente quebrado"
    )
    assert len(df_p2) > len(df_p1), "página 2 não acrescentou linhas"
    novos = set(df_p2["processo"]) - set(df_p1["processo"])
    assert novos, "página 2 não trouxe processos novos (paginação presa)"
    # A página 2 também pagina a tabela de monocráticas (#319): antes, só a
    # de acórdãos avançava, e a página 2 trazia 10 linhas em vez de 20.
    monocraticas_p2 = jus.scraper("tjrr").cjsg_parse(
        [_extract_cdata(
            load_sample("tjrr", "cjsg/step_04_pagina_02_monocraticas.xml"),
            get_datatable_id("dataTablePesquisa2"),
        )]
    )
    assert len(monocraticas_p2) == 10
    assert set(monocraticas_p2["processo"]) <= set(df_p2["processo"])
    assert len(df_p2) == 40, "esperado 10 acórdãos + 10 monocráticas por página"
    # A origem de cada linha, também nas páginas 2+, em que o download junta
    # só as linhas das duas tabelas.
    assert df_p2["tipo_decisao"].tolist() == (
        ["acordao"] * 10 + ["monocratica"] * 10
    ) * 2


@responses.activate(registry=OrderedRegistry)
def test_cjsg_single_page(mocker):
    """Single page scenario: GET + POST inicial only (no AJAX)."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial("cjsg/single_page.html")

    df = jus.scraper("tjrr").cjsg("usucapiao", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0
    assert df["processo"].notna().all(), "processo nulo em alguma linha"
    assert (df["processo"].astype(str).str.len() > 0).mean() >= 0.5, (
        "mais da metade dos processos vazios — parser provavelmente quebrado"
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_no_results(mocker):
    """Zero-hit query returns an empty DataFrame.

    TJRR's backend silently ignores both unknown search terms and date
    filters when applied in isolation; the only combination that
    reliably yields zero rows is an improbable term *together with* an
    impossible date range. The capture script reproduces this combo
    on a fresh session.
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial("cjsg/no_results.html")

    df = jus.scraper("tjrr").cjsg(
        "juscraperprobeztzeroxyz",
        paginas=1,
        data_julgamento_inicio="01/01/2099",
        data_julgamento_fim="31/12/2099",
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


def _get_que_lembra_a_busca(request):
    """GET inicial como o portal responde.

    Com o ``JSESSIONID`` de uma busca anterior, devolve a página de
    resultados, sem o form ``menuinicial``.
    """
    if "JSESSIONID=" in request.headers.get("Cookie", ""):
        return 200, {}, load_sample("tjrr", "cjsg/step_02_search.html")
    return (
        200,
        {"Set-Cookie": "JSESSIONID=sessao-1; Path=/"},
        load_sample("tjrr", "cjsg/step_01_consulta.html"),
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_segunda_busca_na_mesma_instancia_comeca_sessao_nova(mocker):
    """A segunda busca não herda a sessão JSF da primeira.

    Com o ``JSESSIONID`` da busca anterior, o portal devolve a página de
    resultados no GET inicial e ignora o POST da busca nova, trazendo os
    resultados antigos em silêncio (reproduzido ao vivo).
    """
    mocker.patch("time.sleep")
    for termo in ("dano moral", "usucapiao"):
        responses.add_callback(
            responses.GET, INDEX_URL, callback=_get_que_lembra_a_busca,
            content_type="text/html; charset=UTF-8",
        )
        responses.add(
            responses.POST, INDEX_URL,
            body=load_sample("tjrr", "cjsg/step_02_search.html"),
            content_type="text/html; charset=UTF-8",
            match=[urlencoded_body_subset_matcher({get_pesquisa_field_name(): termo})],
        )

    scraper = jus.scraper("tjrr")
    scraper.cjsg("dano moral", paginas=1)
    scraper.cjsg("usucapiao", paginas=1)

    gets = [c.request for c in responses.calls if c.request.method == "GET"]
    assert "JSESSIONID=" not in (gets[1].headers.get("Cookie") or "")


@responses.activate(registry=OrderedRegistry)
def test_cjsg_get_sem_form_de_busca_falha_alto(mocker):
    """Se o GET inicial vier sem o form ``menuinicial``, a busca falha.

    Antes, o POST seguia com o form errado e o portal devolvia os
    resultados da busca anterior, sem aviso.
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, INDEX_URL,
        body=load_sample("tjrr", "cjsg/step_02_search.html"),
        content_type="text/html; charset=UTF-8",
    )
    with pytest.raises(RuntimeError, match="menuinicial"):
        jus.scraper("tjrr").cjsg("usucapiao", paginas=1)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_repetida_sai_uma_vez(mocker):
    """A página 2 pedida duas vezes sai num par de pedidos AJAX só (um por tabela)."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial("cjsg/step_02_search.html")
    add_page_2_ajax()

    brutos = jus.scraper("tjrr").cjsg_download("dano moral", paginas=[1, 2, 2])

    assert len(brutos) == 2
    assert len(responses.calls) == 4


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_2_com_o_formulario_no_lugar_da_resposta_parcial_levanta(mocker):
    """A página 2 volta como o formulário de busca (sessão JSF expirada).

    Antes, a resposta que não era XML passava inteira ao parser, como página
    de resultados.
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial("cjsg/step_02_search.html")
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", "cjsg/step_01_consulta.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[urlencoded_body_subset_matcher({"javax.faces.partial.ajax": "true"})],
    )

    with pytest.raises(ColetaParcialError) as exc_info:
        jus.scraper("tjrr").cjsg_download("dano moral", paginas=range(1, 3))

    causa = exc_info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert "TJRR paginação" in str(causa)
    assert causa.pagina == 2
    assert len(exc_info.value.resultado) == 20


@responses.activate(registry=OrderedRegistry)
def test_cjsg_retomada_completa_nao_abre_o_formulario_nem_busca(mocker, tmp_path):
    """A pasta completa volta sem pedido nenhum: nem o ``GET`` do formulário, que traz as listas e abre a sessão."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial("cjsg/single_page.html")
    primeira = jus.scraper("tjrr").cjsg("usucapiao", paginas=1, retomada=tmp_path / "coleta")
    feitas = len(responses.calls)

    segunda = jus.scraper("tjrr").cjsg("usucapiao", paginas=1, retomada=tmp_path / "coleta")

    assert len(responses.calls) == feitas
    pd.testing.assert_frame_equal(primeira, segunda)
