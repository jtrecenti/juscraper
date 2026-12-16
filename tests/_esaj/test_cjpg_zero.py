"""O zero do ``cjpg`` do eSAJ é confirmado com uma segunda consulta (#1089).

Em 16/12/2026, o CJPG do TJSP respondeu "Não foi encontrado nenhum resultado"
a buscas de um dia com 531, 552 e 567 sentenças, com os filtros preenchidos
no formulário; repetidas, as buscas trouxeram o total. O ``no_results.html``
de cada tribunal faz o papel da resposta vazia.
"""
from __future__ import annotations

import warnings

import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from tests._helpers import load_sample_bytes

TRIBUNAIS = ["tjsp", "tjms"]


def _pesquisar(tribunal: str, *samples: str) -> str:
    url = f"{jus.scraper(tribunal).BASE_URL}cjpg/pesquisar.do"
    for sample in samples:
        responses.add(
            responses.GET, url, body=load_sample_bytes(tribunal, f"cjpg/{sample}.html"),
            content_type="text/html; charset=utf-8",
        )
    return url


def _pedidos(url: str) -> int:
    return sum(chamada.request.url.startswith(url) for chamada in responses.calls)  # type: ignore[union-attr]


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate(registry=OrderedRegistry)
def test_zero_falso_vira_o_total_na_segunda_consulta(tribunal, tmp_path):
    url = _pesquisar(tribunal, "no_results", "single_page")

    df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("jurimétrica")

    assert len(df) == 2
    assert _pedidos(url) == 2


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@pytest.mark.parametrize("caminho", ["paginas", "retomada"])
@responses.activate(registry=OrderedRegistry)
def test_zero_falso_e_confirmado_com_paginas_e_com_retomada(tribunal, caminho, tmp_path):
    """Todo caminho pede a página 1 pela mesma função (#1088: o zero apareceu com ``paginas=[1, 2]``)."""
    url = _pesquisar(tribunal, "no_results", "single_page")
    extra = {"paginas": [1]} if caminho == "paginas" else {"retomada": tmp_path / "retomada"}

    df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("jurimétrica", **extra)

    assert len(df) == 2
    assert _pedidos(url) == 2


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate(registry=OrderedRegistry)
def test_zero_confirmado_devolve_vazio(tribunal, tmp_path):
    url = _pesquisar(tribunal, "no_results", "no_results")

    df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("juscraper_probe_zero_hits_xyzqwe")

    assert df.empty
    assert _pedidos(url) == 2


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate(registry=OrderedRegistry)
def test_count_only_confirma_o_zero(tribunal):
    url = _pesquisar(tribunal, "no_results", "single_page")

    assert jus.scraper(tribunal).cjpg("jurimétrica", count_only=True) == 2
    assert _pedidos(url) == 2


@responses.activate(registry=OrderedRegistry)
def test_busca_com_resultados_nao_e_repetida(tmp_path):
    url = _pesquisar("tjsp", "single_page")

    jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("jurimétrica")

    assert _pedidos(url) == 1


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate(registry=OrderedRegistry)
def test_zero_confirmado_depois_de_respostas_demoradas_avisa(tribunal, tmp_path, mocker):
    """O zero falso chega depois de cerca de 30 s, o tempo estourado do portal (#1089, #1088)."""
    _pesquisar(tribunal, "no_results", "no_results")
    mocker.patch("juscraper.courts._esaj.cjpg_download._segundos", return_value=32.0)

    with pytest.warns(UserWarning, match=r"duas vezes, depois de 32 s e 32 s.*o zero pode ser falso"):
        df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("roubo", paginas=[1, 2])

    assert df.empty


@pytest.mark.parametrize(
    ("segundos", "samples"),
    [(0.4, ("no_results", "no_results")), (32.0, ("no_results", "single_page"))],
    ids=["zero_rapido", "zero_falso_desfeito"],
)
@responses.activate(registry=OrderedRegistry)
def test_zero_rapido_ou_desfeito_nao_avisa(segundos, samples, tmp_path, mocker):
    _pesquisar("tjsp", *samples)
    mocker.patch("juscraper.courts._esaj.cjpg_download._segundos", return_value=segundos)

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("jurimétrica")
