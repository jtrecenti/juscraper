"""Offline contract tests for TRF3 ``cjsg`` (busca de jurisprudência).

The HTTP flow is mocked with ``responses`` in order (``OrderedRegistry``):
opening GET, form POST (302 to page 1) and one GET per extra page. Bodies are
real pages captured by ``tests/fixtures/capture/trf3_cjsg.py``.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, RetryExhaustedError
from juscraper.courts.trf3.cjsg_download import (
    BASE_URL,
    CJSG_HEADERS,
    INDEX_URL,
    PAGE_URL,
    SEARCH_URL,
    build_cjsg_payload,
)
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3
from tests._helpers import (
    AKAMAI_ACCESS_DENIED,
    assert_no_mojibake,
    leituras_do_corpo,
    load_sample_bytes,
)
from tests.trf3._cjsg_mock import FIRST_PAGE_URL, HTML, add_page, add_search, sample

CJSG_MIN_COLUMNS = {
    "processo", "classe", "orgao_julgador", "relator", "relator_acordao",
    "data_julgamento", "data_publicacao", "meio_publicacao", "ementa",
    "base", "url_inteiro_teor", "inteiro_teor",
}
SEMESTRE = {"data_julgamento_inicio": "2026-01-01", "data_julgamento_fim": "2026-06-30"}


def _semestre(pesquisa: str, base: str = "acordaos") -> dict[str, str]:
    """POST body for ``SEMESTRE``: julgamento between 01/01/2026 and 30/06/2026."""
    filtros = InputCJSGTRF3.model_validate({
        "pesquisa": pesquisa, "base": base, "data_julgamento_inicio": "01/01/2026", "data_julgamento_fim": "30/06/2026",
    })
    return build_cjsg_payload(filtros)


def _numero(numero_processo: str) -> dict[str, str]:
    """POST body of a search by process number alone, without free text."""
    return build_cjsg_payload(InputCJSGTRF3(pesquisa="", numero_processo=numero_processo))


@responses.activate(registry=OrderedRegistry)
def test_cjsg_typical_com_paginacao(mocker):
    """Two pages: page 1 comes from the POST redirect, page 2 from ``np=2``."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "results_normal_page_02.html")

    df = jus.scraper("trf3").cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) == 20
    assert df["processo"].is_unique
    assert (df["base"] == "acordaos").all()
    assert df["ementa"].notna().all()
    assert df["inteiro_teor"].notna().all()
    assert all(isinstance(d, dt.date) for d in df["data_julgamento"])
    assert df["processo"].str.fullmatch(r"\d{7}-\d{2}\.\d{4}\.4\.03\.\d{4}").all()
    assert_no_mojibake(" ".join(df["ementa"]), contexto="ementas TRF3 cjsg")
    assert len(responses.calls) == 4


@responses.activate(registry=OrderedRegistry)
def test_cjsg_relator_para_acordao_e_publicacao(mocker):
    """The first sample row has a ``relator para acórdão`` and a DJEN publication."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")

    df = jus.scraper("trf3").cjsg("medicamento", paginas=1, **SEMESTRE)

    primeira = df.iloc[0]
    assert primeira["processo"] == "5001743-27.2026.4.03.0000"
    assert primeira["classe"] == "AI - AGRAVO DE INSTRUMENTO"
    assert primeira["orgao_julgador"] == "3ª Turma"
    assert primeira["relator"] == "Desembargador Federal NERY DA COSTA JUNIOR"
    assert primeira["relator_acordao"] == "Desembargadora Federal CONSUELO YATSUDA MOROMIZATO YOSHIDA"
    assert primeira["data_julgamento"] == dt.date(2026, 6, 30)
    assert primeira["data_publicacao"] == dt.date(2026, 7, 7)
    assert primeira["meio_publicacao"] == "DJEN"
    assert primeira["url_inteiro_teor"].endswith("processo=50017432720264030000")
    # O termo pesquisado vem destacado com <em> no meio da frase; não pode partir a linha.
    assert "obtenção do medicamento Dordaviprona" in primeira["ementa"]
    assert primeira["ementa"].startswith("PODER JUDICIÁRIO\n")
    assert "Relatora do Acórdão" in primeira["inteiro_teor"]
    assert df["meio_publicacao"].isin({"DJEN", "Intimação via sistema"}).all()


@responses.activate(registry=OrderedRegistry)
def test_cjsg_single_page_paginas_none(mocker):
    """``paginas=None`` reads the total (2 documents) and stops after the POST."""
    mocker.patch("time.sleep")
    add_search(_numero("5001743-27.2026.4.03.0000"), "single_page.html")

    df = jus.scraper("trf3").cjsg(numero_processo="5001743-27.2026.4.03.0000")

    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) == 2
    assert (df["processo"] == "5001743-27.2026.4.03.0000").all()
    assert len(responses.calls) == 3


@pytest.mark.parametrize("paginas", [None, 1, range(1, 3)])
@responses.activate(registry=OrderedRegistry)
def test_cjsg_no_results(mocker, paginas):
    """Zero hits returns an empty DataFrame without requesting other pages.

    The "Nenhum Resultado Encontrado" page is a list page: it must not be
    taken for an unrecognized response, with or without explicit ``paginas``.
    """
    mocker.patch("time.sleep")
    add_search(
        _semestre("juscraper_probe_zero_hits_xyzqwe"),
        "no_results.html",
    )

    df = jus.scraper("trf3").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=paginas, **SEMESTRE)

    assert isinstance(df, pd.DataFrame)
    assert df.empty
    assert len(responses.calls) == 3


@pytest.mark.parametrize("paginas", [1, None])
@responses.activate(registry=OrderedRegistry)
def test_cjsg_formulario_no_lugar_da_lista_levanta(mocker, paginas):
    """A 200 with the search form instead of the list is an error, not zero hits."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "index_acordaos.html")

    with pytest.raises(RuntimeError, match="não é a lista de resultados") as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=paginas, **SEMESTRE)

    assert FIRST_PAGE_URL in str(exc_info.value)
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_2_nao_reconhecida_levanta(mocker):
    """Page 1 is a valid list; page 2 comes back as the form and must not be dropped."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "index_acordaos.html")

    with pytest.raises(RuntimeError, match="não é a lista de resultados") as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)

    assert PAGE_URL + "?np=2" in str(exc_info.value)
    assert len(responses.calls) == 4


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_2_com_aviso_de_zero_e_total_positivo_levanta(mocker):
    """Page 1 reports 591 hits; page 2 answers 200 with the zero-hits notice.

    Page 2 is within the total, so it must bring documents: the notice there is
    an error, not an empty page to be skipped.
    """
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "no_results.html")

    with pytest.raises(RuntimeError, match="deveria trazer documentos") as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)

    mensagem = str(exc_info.value)
    assert PAGE_URL + "?np=2" in mensagem
    assert "591 resultados" in mensagem
    assert "manutenção" not in mensagem
    assert len(responses.calls) == 4


@pytest.mark.parametrize(
    ("base", "sample_name", "orgao_preenchido", "tem_url"),
    [
        ("turmas_recursais", "turmas_recursais_page_01.html", True, True),
        ("monocraticas", "monocraticas_page_01.html", False, False),
        ("monocraticas_turmas_recursais", "monocraticas_turmas_recursais_page_01.html", False, False),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_outras_bases(mocker, base, sample_name, orgao_preenchido, tem_url):
    """Each base opens its own tab and, for monocráticas, sends its origin box."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento", base=base), sample_name, base=base)

    df = jus.scraper("trf3").cjsg("medicamento", base=base, paginas=1, **SEMESTRE)

    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) == 10
    assert (df["base"] == base).all()
    assert df["ementa"].notna().all()
    assert df["data_julgamento"].notna().all()
    assert df["orgao_julgador"].notna().all() == orgao_preenchido
    assert df["url_inteiro_teor"].notna().all() == tem_url
    assert responses.calls[0].request.url == INDEX_URL.format(indice={"turmas_recursais": 1}.get(base, 2))


def test_cjsg_parse_layout_antigo():
    """2012 layout: ``e-DJF3 Judicial 1 DATA:...`` without a space, órgão in words."""
    df = jus.scraper("trf3").cjsg_parse([sample("acordaos_2012.html").decode("utf-8")])

    assert len(df) == 10
    primeira = df.iloc[0]
    assert primeira["meio_publicacao"] == "e-DJF3 Judicial 1"
    assert primeira["data_publicacao"] == dt.date(2012, 12, 19)
    assert primeira["data_julgamento"] == dt.date(2012, 12, 13)
    assert primeira["orgao_julgador"] == "TERCEIRA TURMA"
    assert primeira["relator"] == "DESEMBARGADOR FEDERAL CARLOS MUTA"
    assert df["data_publicacao"].notna().all()


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_sem_a_primeira_descarta_a_resposta_do_post(mocker):
    """Asking only page 2 still runs the search; the POST body (page 1) is dropped."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "results_normal_page_02.html")

    brutos = jus.scraper("trf3").cjsg_download("medicamento", paginas=[2], **SEMESTRE)

    assert brutos == [sample("results_normal_page_02.html").decode("utf-8")]


@responses.activate(registry=OrderedRegistry)
def test_cjsg_paginas_alem_do_total_nao_sao_requisitadas(mocker):
    """The single-page search has 1 page; pages 2 and 3 are skipped without a request."""
    mocker.patch("time.sleep")
    add_search(_numero("5001743-27.2026.4.03.0000"), "single_page.html")

    df = jus.scraper("trf3").cjsg(numero_processo="5001743-27.2026.4.03.0000", paginas=range(1, 4))

    assert len(df) == 2
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_cjsg_sessao_expirada_levanta(mocker):
    """A redirect to ``Home/SessaoExpirada`` is an error, not an empty result."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, INDEX_URL.format(indice=0), body=sample("index_acordaos.html"), content_type=HTML)
    responses.add(
        responses.POST, SEARCH_URL, status=302,
        headers={"Location": "/jurisprudencia/Home/SessaoExpirada"},
    )
    responses.add(responses.GET, BASE_URL + "Home/SessaoExpirada", body=b"<html></html>", content_type=HTML)

    with pytest.raises(RuntimeError, match="sessão expirada"):
        jus.scraper("trf3").cjsg("medicamento", paginas=1)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_sessao_expirada_na_pagina_2_levanta(mocker):
    """The session can expire between pages: the ``np=2`` GET redirects to ``Home/SessaoExpirada``."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    responses.add(
        responses.GET, PAGE_URL, status=302,
        headers={"Location": "/jurisprudencia/Home/SessaoExpirada"},
        match=[query_param_matcher({"np": "2"})],
    )
    responses.add(responses.GET, BASE_URL + "Home/SessaoExpirada", body=b"<html></html>", content_type=HTML)

    with pytest.raises(RuntimeError, match="sessão expirada"):
        jus.scraper("trf3").cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)

    assert len(responses.calls) == 5


@pytest.mark.parametrize(
    ("corpo", "referencia"),
    [
        (AKAMAI_ACCESS_DENIED, "18.27f62917.1779623119.a59b1f4c"),
        # 403 do sensor de bot, sem "Access Denied", capturado na consulta processual
        # (pje1g-consultapublica). O do portal de jurisprudência não foi observado;
        # a guarda é a mesma, e a página do portal traz o mesmo ``sec-overlay``.
        (load_sample_bytes("trf3", "cpopg/akamai_403.html"), None),
    ],
    ids=["access_denied", "sensor"],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_bloqueio_akamai_levanta_bot_challenge(mocker, corpo, referencia):
    """The Akamai 403 (``Access Denied`` or the bot-sensor page) stops at the first request, without retry."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, INDEX_URL.format(indice=0), status=403, body=corpo, content_type=HTML)

    with pytest.raises(BotChallengeBlockedError) as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=1)

    assert exc_info.value.reference == referencia
    assert len(responses.calls) == 1


@responses.activate
def test_cjsg_403_comum_segue_para_o_retry(mocker):
    """A 403 without the Akamai ``Access Denied`` body is retried, not a bot block."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        INDEX_URL.format(indice=0),
        status=403,
        body=b"<html><body><h1>Forbidden</h1></body></html>",
        content_type=HTML,
    )

    with pytest.raises(RetryExhaustedError):
        jus.scraper("trf3").cjsg("medicamento", paginas=1)

    assert len(responses.calls) == jus.scraper("trf3").perfis_http["cjsg"].max_retries


@responses.activate(registry=OrderedRegistry)
def test_cjsg_envia_cabecalhos_de_navegador_e_referer(mocker):
    """Every request carries the browser headers; the POST adds Referer and Origin."""
    mocker.patch("time.sleep")
    add_search(_semestre("medicamento"), "no_results.html")

    jus.scraper("trf3").cjsg("medicamento", paginas=1, **SEMESTRE)

    for chamada in responses.calls:
        for nome, valor in CJSG_HEADERS.items():
            assert chamada.request.headers.get(nome) == valor, (chamada.request.url, nome)
    post = responses.calls[1].request
    assert post.method == "POST"
    assert post.headers["Referer"] == INDEX_URL.format(indice=0)
    assert post.headers["Origin"] == "https://web.trf3.jus.br"


@responses.activate(registry=OrderedRegistry)
def test_cjsg_download_le_a_primeira_pagina_uma_vez(mocker):
    """A checagem da lista, o total e a conferência da página 1 saem da mesma leitura do HTML."""
    mocker.patch("time.sleep")
    leituras = leituras_do_corpo(mocker, sample("results_normal_page_01.html"), "utf-8")
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "results_normal_page_02.html")

    paginas = jus.scraper("trf3").cjsg_download("medicamento", paginas=range(1, 3), **SEMESTRE)

    assert len(paginas) == 2
    assert len(leituras) == 1


@responses.activate(registry=OrderedRegistry)
def test_cjsg_retomada_completa_nao_abre_a_aba_nem_busca(mocker, tmp_path):
    """A pasta completa volta sem pedido nenhum: nem o ``GET`` da aba, que traz os dropdowns e abre a sessão."""
    mocker.patch("time.sleep")
    add_search(_numero("5001743-27.2026.4.03.0000"), "single_page.html")
    filtros = {"numero_processo": "5001743-27.2026.4.03.0000", "retomada": tmp_path / "coleta"}
    primeira = jus.scraper("trf3").cjsg(**filtros)
    feitas = len(responses.calls)

    segunda = jus.scraper("trf3").cjsg(**filtros)

    assert len(responses.calls) == feitas
    pd.testing.assert_frame_equal(primeira, segunda)
