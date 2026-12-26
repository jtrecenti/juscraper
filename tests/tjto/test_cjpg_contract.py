"""Offline contract tests for TJTO cjpg (1st instance).

Same Solr backend as ``cjsg`` but ``tip_criterio_inst='1'``. The
``cjpg`` method does *not* invoke ``_fetch_ementa`` — only ``cjsg_ementa``
does — so this contract has no extra GET mocks.
"""
import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjto.download import BASE_URL, PRIMEIRO_GRAU, build_cjsg_payload
from juscraper.courts.tjto.parse import cjsg_parse_manager
from juscraper.courts.tjto.schemas import InputCJPGTJTO
from tests._helpers import corpo_enviado, load_sample

CJPG_FIELDS = {
    "processo", "uuid", "classe", "tipo_julgamento", "assunto",
    "competencia", "relator", "data_autuacao", "data_julgamento",
    "processo_link", "ementa", "inteiro_teor",
}


def _add_post(query: str, *, start: int, sample_path: str) -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjto", sample_path),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[urlencoded_params_matcher(
            build_cjsg_payload(InputCJPGTJTO(pesquisa=query), start=start, escopo=PRIMEIRO_GRAU),
            allow_blank=True,
        )],
    )


@responses.activate
def test_cjpg_typical_com_paginacao(mocker):
    """Two pages: ``start=0`` then ``start=20`` (Solr offset)."""
    mocker.patch("time.sleep")
    _add_post('"dano moral"', start=0, sample_path="cjpg/results_normal_page_01.html")
    _add_post('"dano moral"', start=20, sample_path="cjpg/results_normal_page_02.html")

    df = jus.scraper("tjto").cjpg('"dano moral"', paginas=range(1, 3))

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJPG_FIELDS
    assert len(df) > 0


@responses.activate
def test_cjpg_single_page(mocker):
    """Single-hit query: only one POST."""
    mocker.patch("time.sleep")
    _add_post('"alimentos avoengos"', start=0, sample_path="cjpg/single_page.html")

    df = jus.scraper("tjto").cjpg('"alimentos avoengos"', paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJPG_FIELDS
    assert len(df) == 11


@responses.activate
def test_cjpg_no_results(mocker):
    """Zero-hit query returns an empty DataFrame (not an error)."""
    mocker.patch("time.sleep")
    _add_post("juscraper_probe_zero_hits_xyzqwe", start=0,
              sample_path="cjpg/no_results.html")

    df = jus.scraper("tjto").cjpg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@responses.activate
def test_cjpg_uses_instancia_1(mocker):
    """The cjpg shortcut must always send ``tip_criterio_inst='1'``."""
    mocker.patch("time.sleep")
    _add_post('"dano moral"', start=0, sample_path="cjpg/results_normal_page_01.html")

    jus.scraper("tjto").cjpg('"dano moral"', paginas=1)

    body = corpo_enviado(responses.calls[0].request)
    assert "tip_criterio_inst=1" in body


@pytest.mark.parametrize(
    "sample",
    ["results_normal_page_01.html", "results_normal_page_02.html", "sentencas_page_01.html", "single_page.html"],
)
def test_cjpg_relator_vem_do_rotulo_juiz(sample):
    """No 1º grau o portal rotula o magistrado como "Juiz", e não "Relator": a coluna ``relator`` vem dele."""
    df = cjsg_parse_manager([load_sample("tjto", f"cjpg/{sample}")])

    assert len(df) > 0
    assert (df["relator"].str.len() > 0).all()


def test_cjpg_rotulo_desconhecido_avisa():
    """Rótulo que o parser não conhece (o portal renomeou o campo) avisa, em vez de esvaziar a coluna em silêncio."""
    html = load_sample("tjto", "cjpg/single_page.html").replace("> Juiz   <", "> Magistrado   <")

    with pytest.warns(UserWarning, match="Magistrado"):
        df = cjsg_parse_manager([html])

    assert (df["relator"] == "").all()
