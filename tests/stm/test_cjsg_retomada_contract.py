"""Contrato da ``retomada=`` no cjsg do STM: portal HTML do laço comum."""
import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.stm.download import BASE_URL, build_cjsg_params
from tests._helpers import load_sample, params_enviados
from tests._pyarrow import requer_pyarrow

pytestmark = requer_pyarrow

PESQUISA = '"corrupção ativa"'


def _add_page(pagina: int, *, falha: bool = False) -> None:
    kwargs = {"status": 404} if falha else {"body": load_sample("stm", f"cjsg/results_normal_page_{pagina:02d}.html")}
    responses.add(
        responses.GET,
        BASE_URL,
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_cjsg_params(PESQUISA, pagina, "ementa"))],
        **kwargs,
    )


@responses.activate
def test_retomada_continua_sem_repetir_paginas(mocker, tmp_path):
    """A falha na página 3 guarda 1 e 2; a retomada pede a 1 (total) e a 3; igual à coleta sem retomada."""
    mocker.patch("time.sleep")
    stm = jus.scraper("stm", sleep_time=0)
    for pagina in (1, 2, 3):
        _add_page(pagina)
    sem_retomada = stm.cjsg(PESQUISA)
    responses.reset()

    _add_page(1)
    _add_page(2)
    _add_page(3, falha=True)
    pasta = tmp_path / "stm"
    with pytest.raises(ColetaParcialError) as erro:
        stm.cjsg(PESQUISA, retomada=pasta)
    assert len(erro.value.resultado) == 200
    assert "mesma retomada=" in str(erro.value)
    responses.reset()

    _add_page(1)
    _add_page(3)
    df = jus.scraper("stm", sleep_time=0).cjsg(PESQUISA, retomada=pasta)

    assert [params_enviados(call.request)["start"] for call in responses.calls] == ["0", "200"]
    pd.testing.assert_frame_equal(df, sem_retomada)


@responses.activate
def test_coleta_completa_nao_requisita(mocker, tmp_path):
    mocker.patch("time.sleep")
    for pagina in (1, 2, 3):
        _add_page(pagina)
    stm = jus.scraper("stm", sleep_time=0)
    primeira = stm.cjsg(PESQUISA, retomada=tmp_path)
    responses.reset()

    segunda = stm.cjsg(PESQUISA, retomada=tmp_path)

    assert not responses.calls
    pd.testing.assert_frame_equal(primeira, segunda)
    assert stm.cjsg_download(PESQUISA, retomada=tmp_path) == str(tmp_path)


def test_outra_busca_na_mesma_pasta_levanta_antes_de_requisitar(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    with responses.RequestsMock() as rsps:
        with pytest.raises(ValueError, match="corrompido"):
            jus.scraper("stm").cjsg(PESQUISA, retomada=tmp_path)
        assert not rsps.calls
