"""Offline contract tests for TJAC cjsg.

Mocks ``resultadoCompleta.do`` + ``trocaDePagina.do`` with captured samples
(see ``tests/fixtures/capture/tjac.py``) and asserts the public DataFrame
contract. Covers typical multi-page, single-page, and zero-result scenarios.
"""
from datetime import UTC, datetime

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import load_sample_bytes
from tests.fixtures.capture._util import make_esaj_body

BASE = "https://esaj.tjac.jus.br/cjsg"
CJSG_MIN_COLUMNS = {"processo", "cd_acordao", "cd_foro", "ementa"}


def _add_post(pesquisa: str, tipo_decisao: str = "acordao") -> None:
    responses.add(
        responses.POST,
        f"{BASE}/resultadoCompleta.do",
        body=load_sample_bytes("tjac", "cjsg/post_initial.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[urlencoded_params_matcher(make_esaj_body(pesquisa, tipo_decisao=tipo_decisao), allow_blank=True)],
    )


def _add_get(pagina: int, sample_path: str, tipo_decisao: str = "acordao") -> None:
    tipo = "A" if tipo_decisao == "acordao" else "D"
    responses.add(
        responses.GET,
        f"{BASE}/trocaDePagina.do",
        body=load_sample_bytes("tjac", sample_path),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": tipo, "pagina": str(pagina)})],
    )


@responses.activate
def test_cjsg_typical_com_paginacao(tmp_path, mocker):
    """Typical multi-page query returns a DataFrame with the minimum schema."""
    mocker.patch("time.sleep")
    _add_post("dano moral")
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, "cjsg/results_normal_page_02.html")

    df = jus.scraper("tjac", download_path=str(tmp_path)).cjsg(
        "dano moral", paginas=range(1, 3)
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjsg_single_page(tmp_path, mocker):
    """Query whose hits fit in one page skips the per-page loop."""
    mocker.patch("time.sleep")
    _add_post("usucapiao extraordinario predio rural familia")
    _add_get(1, "cjsg/single_page.html")

    df = jus.scraper("tjac", download_path=str(tmp_path)).cjsg(
        "usucapiao extraordinario predio rural familia", paginas=1
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjsg_no_results(tmp_path, mocker):
    """Zero-result query returns an empty DataFrame instead of raising."""
    mocker.patch("time.sleep")
    _add_post("juscraper_probe_zero_hits_xyzqwe")
    _add_get(1, "cjsg/no_results.html")

    df = jus.scraper("tjac", download_path=str(tmp_path)).cjsg(
        "juscraper_probe_zero_hits_xyzqwe", paginas=1
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@responses.activate
def test_cjsg_monocratica_single_page(tmp_path, mocker):
    """Busca de monocráticas: ``D`` no POST e no GET, colunas e uma única página.

    A contagem pelo input ``-D`` está em ``TestCJSGNResultsInputDeclarado``.
    """
    mocker.patch("time.sleep")
    _add_post("usucapiao rural familia", tipo_decisao="monocratica")
    _add_get(1, "cjsg/monocratica_single_page.html", tipo_decisao="monocratica")

    df = jus.scraper("tjac", download_path=str(tmp_path)).cjsg(
        "usucapiao rural familia", tipo_decisao="monocratica"
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) == 5  # todas as linhas do sample
    assert len(responses.calls) == 2  # POST + 1 GET: o total cabe em uma página


@responses.activate
def test_cjsg_count_only_via_esaj_base(tmp_path, mocker):
    """Smoke: ``count_only=True`` em TJAC funciona via base eSAJ (issue #92).

    Confirma que o ramo count_only declarado em :class:`EsajSearchScraper`
    nao depende do override TJSP — vale tambem para TJAC/TJAL/TJAM/TJCE/
    TJMS que herdam direto.
    """
    sleep = mocker.patch("time.sleep")
    _add_post("dano moral")
    _add_get(1, "cjsg/results_normal_page_01.html")
    scraper = jus.scraper("tjac", download_path=str(tmp_path))

    n = scraper.cjsg("dano moral", count_only=True)

    assert isinstance(n, int)
    assert n == 13929  # totalResultadoAbaRetornoFiltro-A no sample
    assert len(responses.calls) == 2  # POST + 1 GET, sem pagina 2
    # Entre o POST e o GET, a pausa configurada; o UA educado, não o do Chrome (só TJSP).
    sleep.assert_called_once_with(scraper.sleep_time)
    assert responses.calls[0].request.headers["User-Agent"].startswith("juscraper/")


@responses.activate
def test_cjsg_count_only_sem_auto_chunk_manda_as_datas_no_post(tmp_path, mocker):
    """Com ``auto_chunk=False``, o probe único leva as datas de julgamento no POST."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/resultadoCompleta.do",
        body=load_sample_bytes("tjac", "cjsg/post_initial.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[urlencoded_params_matcher(
            make_esaj_body("dano moral", data_julgamento_inicio="01/02/2020", data_julgamento_fim="30/06/2020"),
            allow_blank=True,
        )],
    )
    _add_get(1, "cjsg/results_normal_page_01.html")

    n = jus.scraper("tjac", download_path=str(tmp_path)).cjsg(
        "dano moral",
        data_julgamento_inicio="01/02/2020",
        data_julgamento_fim="30/06/2020",
        auto_chunk=False,
        count_only=True,
    )

    assert n == 13929
    assert len(responses.calls) == 2


@responses.activate
def test_cjsg_count_only_sem_pesquisa_levanta_antes_do_pedido(tmp_path):
    """``pesquisa=None`` no ``count_only`` levanta como no caminho normal, sem tocar o portal."""
    scraper = jus.scraper("tjac", download_path=str(tmp_path))

    with pytest.raises(TypeError, match="'pesquisa'"):
        scraper.cjsg(None, count_only=True)  # type: ignore[call-overload]  # entrada inválida de propósito

    assert not responses.calls


@responses.activate
def test_cjsg_count_only_pagina_sem_contagem_levanta_com_o_tribunal(tmp_path, mocker):
    """Página sem a contagem levanta com a sigla do tribunal no erro.

    Nenhuma captura traz essa página (o eSAJ atual sempre manda o input de
    total), então o HTML mínimo do formulário de consulta fica aqui.
    """
    mocker.patch("time.sleep")
    _add_post("dano moral")
    responses.add(
        responses.GET,
        f"{BASE}/trocaDePagina.do",
        body='<html><body><form id="consultaForm"></form></body></html>',
        status=200,
        content_type="text/html; charset=latin-1",
    )

    with pytest.raises(PaginaInesperadaError, match=r"^TJAC: ") as erro:
        jus.scraper("tjac", download_path=str(tmp_path)).cjsg("dano moral", count_only=True)

    assert erro.value.tribunal == "TJAC"


def test_cjsg_count_only_rejects_long_data_publicacao_window(tmp_path):
    """count_only=True com data_publicacao_* > 366d levanta ValueError (#92).

    O auto-chunk so pivota em ``data_julgamento`` — ``data_publicacao`` nao
    e dividida em janelas. O caminho normal valida o intervalo de
    publicacao via ``apply_input_pipeline_search(max_dias=366)``; o probe
    ``_cjsg_count_only`` precisa replicar para nao deixar passar janela
    > 366d silenciosamente para o backend.
    """
    scraper = jus.scraper("tjac", download_path=str(tmp_path))
    with pytest.raises(
        ValueError, match=r"^O eSAJ aceita no máximo 1 ano.* 'data_publicacao_inicio' e 'data_publicacao_fim'",
    ):
        scraper.cjsg(
            "dano moral",
            data_publicacao_inicio="01/01/2020",
            data_publicacao_fim="01/01/2022",
            count_only=True,
        )


@responses.activate
def test_cjsg_paginas_sem_a_primeira_nao_inclui_a_pagina_1(tmp_path, mocker):
    """``paginas=[2]`` traz só a página 2, embora a 1 venha no primeiro GET.

    A página 1 é pedida sempre, porque dela sai o total de páginas; antes, era
    gravada sempre, e o parse do diretório devolvia as linhas dela junto.
    """
    mocker.patch("time.sleep")
    _add_post("dano moral")
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, "cjsg/results_normal_page_02.html")
    scraper = jus.scraper("tjac", download_path=str(tmp_path))

    so_a_2 = scraper.cjsg("dano moral", paginas=[2])
    responses.calls.reset()
    _add_post("dano moral")
    so_a_1 = scraper.cjsg("dano moral", paginas=[1])
    responses.calls.reset()
    as_duas = scraper.cjsg("dano moral", paginas=[1, 2])

    assert not so_a_2.empty
    assert set(so_a_2["cd_acordao"]).isdisjoint(so_a_1["cd_acordao"])
    assert len(as_duas) == len(so_a_1) + len(so_a_2)


@responses.activate
def test_cjsg_paginas_todas_alem_do_total_devolve_vazio(tmp_path, mocker):
    """Só páginas além do total: nenhuma linha, e nenhum GET além do primeiro."""
    mocker.patch("time.sleep")
    _add_post("dano moral")
    _add_get(1, "cjsg/results_normal_page_01.html")

    df = jus.scraper("tjac", download_path=str(tmp_path)).cjsg("dano moral", paginas=[10_000])

    assert df.empty
    assert len(responses.calls) == 2  # POST + GET da página 1, para a contagem


@responses.activate
def test_cjsg_downloads_no_mesmo_segundo_nao_misturam_paginas(tmp_path, mocker):
    """Duas chamadas diretas não reutilizam o diretório nem arquivos da primeira."""
    mocker.patch("time.sleep")
    mocker.patch("juscraper.courts._esaj.download.datetime").now.return_value = datetime(2026, 11, 16, tzinfo=UTC)
    _add_post("dano moral")
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, "cjsg/results_normal_page_02.html")
    scraper = jus.scraper("tjac", download_path=str(tmp_path))

    primeira = scraper.cjsg_download("dano moral", paginas=[1])
    segunda = scraper.cjsg_download("dano moral", paginas=[2])

    assert primeira != segunda
    assert len(scraper.cjsg_parse(segunda)) == 20
