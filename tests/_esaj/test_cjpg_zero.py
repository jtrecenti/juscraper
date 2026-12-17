"""O zero do ``cjpg`` do eSAJ é confirmado com novas consultas (#1089).

Em 16/12/2026, o CJPG do TJSP respondeu "Não foi encontrado nenhum resultado"
a buscas de um dia com 531, 552 e 567 sentenças, com os filtros preenchidos
no formulário; repetidas, as buscas trouxeram o total. O zero falso chega
depois de cerca de 30 s, e enquanto o zero chega demorado a busca é repetida,
como no pacote ``tjsp``, de José de Jesus Filho. O ``no_results.html`` de cada
tribunal faz o papel da resposta vazia.
"""
from __future__ import annotations

import warnings

import pytest
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.courts._esaj.schemas import InputCJPGEsaj
from juscraper.utils.pagination.retomada import identidade_da_busca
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
def espera(mocker):
    """As pausas entre as consultas, sem esperar de verdade."""
    return mocker.patch("time.sleep")


def _tempos(mocker, *segundos: float) -> None:
    """Cada resposta da busca, na ordem, demora o tempo dado; as seguintes, o último."""
    def _segundos(_resposta):
        return segundos[min(len(responses.calls), len(segundos)) - 1]

    mocker.patch("juscraper.courts._esaj.cjpg_download._segundos", side_effect=_segundos)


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
def test_zero_demorado_e_repetido_ate_cinco_consultas_e_avisa(tribunal, tmp_path, mocker, espera):
    """O zero falso chega depois de cerca de 30 s, o tempo estourado do portal (#1089, #1088)."""
    url = _pesquisar(tribunal, *["no_results"] * 5)
    _tempos(mocker, 32.0)

    with pytest.warns(UserWarning, match=r"em 5 consultas, a última depois de 32 s.*o zero pode ser falso"):
        df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("roubo", paginas=[1, 2])

    assert df.empty
    assert _pedidos(url) == 5
    pausas = [chamada.args[0] for chamada in espera.call_args_list]
    assert pausas == pytest.approx([10, 30, 60, 90], abs=1)


@responses.activate(registry=OrderedRegistry)
def test_zero_demorado_desfeito_na_terceira_consulta(tmp_path, mocker):
    url = _pesquisar("tjsp", "no_results", "no_results", "single_page")
    _tempos(mocker, 32.0, 33.0, 31.0)

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("roubo")

    assert len(df) == 2
    assert _pedidos(url) == 3


@pytest.mark.parametrize(
    ("segundos", "samples"),
    [
        ((0.4,), ("no_results", "no_results")),
        ((32.0, 0.4), ("no_results", "no_results")),
        ((32.0,), ("no_results", "single_page")),
    ],
    ids=["zero_rapido", "zero_demorado_e_depois_rapido", "zero_falso_desfeito"],
)
@responses.activate(registry=OrderedRegistry)
def test_zero_rapido_na_segunda_consulta_para_sem_aviso(segundos, samples, tmp_path, mocker):
    url = _pesquisar("tjsp", *samples)
    _tempos(mocker, *segundos)

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("jurimétrica")

    assert _pedidos(url) == 2


@responses.activate(registry=OrderedRegistry)
def test_tentativas_no_zero_limita_as_consultas_tambem_no_count_only(mocker):
    url = _pesquisar("tjsp", "no_results", "no_results")
    _tempos(mocker, 32.0)

    with pytest.warns(UserWarning, match=r"em 2 consultas"):
        assert jus.scraper("tjsp").cjpg("roubo", count_only=True, tentativas_no_zero=2) == 0

    assert _pedidos(url) == 2


@pytest.mark.parametrize(("segundos", "avisa"), [(0.4, False), (32.0, True)])
@responses.activate(registry=OrderedRegistry)
def test_tentativas_no_zero_1_desliga_a_confirmacao(segundos, avisa, tmp_path, mocker):
    url = _pesquisar("tjsp", "no_results")
    _tempos(mocker, segundos)

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("roubo", tentativas_no_zero=1)

    assert df.empty
    assert _pedidos(url) == 1
    assert any("sem resultados uma vez" in str(a.message) for a in avisos) is avisa


@pytest.mark.parametrize("tentativas_no_zero", [0, 11])
def test_tentativas_no_zero_fora_de_1_a_10_e_recusado(tentativas_no_zero):
    with pytest.raises(ValidationError, match="tentativas_no_zero"):
        InputCJPGEsaj(pesquisa="roubo", tentativas_no_zero=tentativas_no_zero)


def test_tentativas_no_zero_fica_fora_da_busca_da_retomada():
    padrao = identidade_da_busca(InputCJPGEsaj(pesquisa="roubo"), tribunal="TJSP", metodo="cjpg")
    outra = identidade_da_busca(InputCJPGEsaj(pesquisa="roubo", tentativas_no_zero=2), tribunal="TJSP", metodo="cjpg")

    assert outra == padrao
    assert "tentativas_no_zero" not in padrao["busca"]
