"""O zero do ``cjpg`` do eSAJ é confirmado com uma segunda consulta (#1089).

Em 16/12/2026, o CJPG do TJSP respondeu "Não foi encontrado nenhum resultado"
a buscas de um dia com 531, 552 e 567 sentenças, com os filtros preenchidos
no formulário; repetidas, as buscas trouxeram o total. O ``no_results.html``
de cada tribunal faz o papel da resposta vazia.
"""
from __future__ import annotations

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
