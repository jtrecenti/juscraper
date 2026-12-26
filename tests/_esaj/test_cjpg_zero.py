"""O zero do ``cjpg`` do eSAJ é confirmado com novas consultas (#1089).

Em 16/12/2026, o CJPG do TJSP respondeu "Não foi encontrado nenhum resultado"
a buscas de um dia com 531, 552 e 567 sentenças, com os filtros preenchidos
no formulário; repetidas, as buscas trouxeram o total. O zero falso chega
depois de cerca de 30 s. A segunda consulta confirma o zero, e, enquanto ele
vem demorado, a busca é repetida, como no pacote ``tjsp``, de José de Jesus
Filho (#1468). O ``no_results.html`` de cada
tribunal faz o papel da resposta vazia.
"""
from __future__ import annotations

import warnings

import pytest
import requests
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.common.identidade import identidade_da_busca
from juscraper.courts._esaj.exceptions import BuscaVaziaRepetidaWarning
from juscraper.courts._esaj.schemas import InputCJPGEsaj
from tests._helpers import chamadas_para, load_sample_bytes, relogio_do_intervalo

TRIBUNAIS = ["tjsp", "tjms"]
AVISO_DO_ZERO = r"cjpg: a busca( de \S+ a \S+)? voltou sem resultados"


def _pesquisar(tribunal: str, *samples: str) -> str:
    url = f"{jus.scraper(tribunal).BASE_URL}cjpg/pesquisar.do"
    for sample in samples:
        responses.add(
            responses.GET, url, body=load_sample_bytes(tribunal, f"cjpg/{sample}.html"),
            content_type="text/html; charset=utf-8",
        )
    return url


def _pedidos(url: str) -> int:
    return len(chamadas_para(url))


@pytest.fixture(autouse=True)
def espera(mocker):
    """As pausas entre as consultas, com o relógio do intervalo parado."""
    return relogio_do_intervalo(mocker)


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
def test_zero_rapido_na_segunda_consulta_e_aceito(tribunal, tmp_path, espera):
    """#1468: eram cinco consultas e 190 s de pausas em toda busca vazia."""
    url = _pesquisar(tribunal, *["no_results"] * 2)

    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=AVISO_DO_ZERO)
        df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("juscraper_probe_zero_hits_xyzqwe")

    assert df.empty
    assert _pedidos(url) == 2
    assert espera == [10]


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate(registry=OrderedRegistry)
def test_count_only_confirma_o_zero(tribunal):
    url = _pesquisar(tribunal, "no_results", "single_page")

    assert jus.scraper(tribunal).cjpg("jurimétrica", count_only=True) == 2
    assert _pedidos(url) == 2


@responses.activate(registry=OrderedRegistry)
def test_count_only_da_busca_grande_desfaz_o_zero_falso():
    """#1099: a página de "nenhum resultado" (``div.aviso``, sem resumo) a uma busca com milhões de sentenças.

    Na 0.7.0, ``cjpg("tráfico", count_only=True)`` devolveu 0 em 3 de 37
    consultas; a mesma busca, segundos depois, trazia "Resultados 1 a 10 de
    581626".
    """
    url = _pesquisar("tjsp", "no_results", "results_normal_page_01")

    assert jus.scraper("tjsp").cjpg("tráfico", count_only=True) == 3565472
    assert _pedidos(url) == 2


@responses.activate(registry=OrderedRegistry)
def test_auto_chunk_nao_soma_o_zero_falso_de_uma_janela():
    """#1099: com ``auto_chunk``, a janela zerada pelo portal entrava na soma (``somar_contagens_por_janela``)."""
    url = _pesquisar("tjsp", "results_normal_page_01", "no_results", "single_page")

    n = jus.scraper("tjsp").cjpg(
        "tráfico", data_disponibilizacao_inicio="02/01/2020", data_disponibilizacao_fim="01/01/2022", count_only=True,
    )

    assert n == 3565472 + 2
    assert _pedidos(url) == 3


@responses.activate(registry=OrderedRegistry)
def test_aviso_do_zero_demorado_diz_qual_janela_do_auto_chunk_zerou(mocker):
    """#1099: sem as datas no aviso, não havia pista de qual janela entrou zerada na soma."""
    _pesquisar("tjsp", "results_normal_page_01", *["no_results"] * 2)
    _tempos(mocker, 1.0, 32.0)

    with pytest.warns(UserWarning, match=r"a busca de 02/01/2021 a 01/01/2022 voltou sem resultados em 2 consultas"):
        n = jus.scraper("tjsp").cjpg(
            "tráfico", data_disponibilizacao_inicio="02/01/2020", data_disponibilizacao_fim="01/01/2022",
            count_only=True, tentativas_no_zero=2,
        )

    assert n == 3565472


@pytest.mark.parametrize(
    "falha",
    [requests.exceptions.ReadTimeout("prazo"), requests.exceptions.ConnectionError("caiu"), 500],
    ids=["prazo", "conexao", "status_500"],
)
@responses.activate(registry=OrderedRegistry)
def test_nova_consulta_que_falha_mantem_o_zero(falha, tmp_path):
    """Sem isso, um prazo estourado ou um 500 na confirmação trocava a busca vazia de verdade por um erro."""
    url = _pesquisar("tjsp", "no_results")
    if isinstance(falha, int):
        responses.add(responses.GET, url, status=falha)
    else:
        responses.add(responses.GET, url, body=falha)

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("juscraper_probe_zero_hits_xyzqwe")

    assert df.empty
    assert _pedidos(url) == 2


@responses.activate(registry=OrderedRegistry)
def test_nova_consulta_com_falha_que_nao_passa_sobe():
    url = _pesquisar("tjsp", "no_results")
    responses.add(responses.GET, url, body=requests.exceptions.InvalidURL("url"))

    with pytest.raises(requests.exceptions.InvalidURL):
        jus.scraper("tjsp").cjpg("juscraper_probe_zero_hits_xyzqwe", count_only=True)


@responses.activate(registry=OrderedRegistry)
def test_busca_com_resultados_nao_e_repetida(tmp_path):
    url = _pesquisar("tjsp", "single_page")

    jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("jurimétrica")

    assert _pedidos(url) == 1


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate(registry=OrderedRegistry)
def test_zero_demorado_ate_a_ultima_consulta_avisa(tribunal, tmp_path, mocker, espera):
    """O zero falso chega depois de cerca de 30 s, o tempo estourado do portal (#1089, #1088)."""
    url = _pesquisar(tribunal, *["no_results"] * 5)
    _tempos(mocker, 0.4, 32.0)

    with pytest.warns(UserWarning, match=r"em 5 consultas, a última depois de 32 s.*o zero pode ser falso"):
        df = jus.scraper(tribunal, download_path=str(tmp_path)).cjpg("roubo", paginas=[1, 2])

    assert df.empty
    assert _pedidos(url) == 5
    assert espera == [10, 30, 60, 90]


@responses.activate(registry=OrderedRegistry)
def test_zero_demorado_desfeito_na_terceira_consulta(tmp_path, mocker):
    url = _pesquisar("tjsp", "no_results", "no_results", "single_page")
    _tempos(mocker, 32.0, 33.0, 31.0)

    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=AVISO_DO_ZERO)
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("roubo")

    assert len(df) == 2
    assert _pedidos(url) == 3


@responses.activate(registry=OrderedRegistry)
def test_zero_rapido_depois_dos_demorados_e_aceito_sem_aviso(tmp_path, mocker):
    url = _pesquisar("tjsp", *["no_results"] * 3)
    _tempos(mocker, 32.0, 32.0, 0.4)

    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=AVISO_DO_ZERO)
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg("roubo")

    assert df.empty
    assert _pedidos(url) == 3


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


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@pytest.mark.parametrize(
    ("tentativas", "trechos"),
    [(5, ("repetida em 10 s", "até 5 consultas", "até 190 s")), (2, ("repetida em 10 s",))],
)
@responses.activate(registry=OrderedRegistry)
def test_aviso_da_repeticao_sai_antes_da_primeira_pausa(tribunal, tentativas, trechos, espera, mocker):
    """#1468: a repetição só saía no log, e a busca vazia parecia travada por mais de 3 minutos."""
    _pesquisar(tribunal, *["no_results"] * tentativas)
    _tempos(mocker, 32.0)
    esperas_no_aviso = []
    mocker.patch("juscraper.common.avisos.warnings.warn", side_effect=lambda *a, **_k: esperas_no_aviso.append(
        (len(espera), str(a[0]), a[1])
    ))

    assert jus.scraper(tribunal).cjpg("roubo", count_only=True, tentativas_no_zero=tentativas) == 0

    [(feitas, mensagem, _)] = [a for a in esperas_no_aviso if a[2] is BuscaVaziaRepetidaWarning]
    assert feitas == 0
    assert all(trecho in mensagem for trecho in (*trechos, "tentativas_no_zero"))
    assert ("consultas no total" in mensagem) is (tentativas > 2)
    assert sum(espera) == (190 if tentativas == 5 else 10)


@pytest.mark.parametrize("count_only", [True, False])
@responses.activate(registry=OrderedRegistry)
def test_aviso_da_repeticao_sai_uma_vez_por_chamada(count_only, tmp_path):
    """Uma vez na busca dividida, e não por ano vazio; no laço, uma em cada busca vazia."""
    _pesquisar("tjsp", *["no_results"] * 12)
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("default")
        for termo in ("roubo", "furto"):
            tjsp.cjpg(
                termo, data_disponibilizacao_inicio="01/01/2015", data_disponibilizacao_fim="31/12/2017",
                count_only=count_only, tentativas_no_zero=2,
            )

    textos = [str(a.message) for a in avisos if a.category is BuscaVaziaRepetidaWarning]
    assert len(textos) == 2
    assert "'roubo' de 01/01/2015" in textos[0]
    assert "'furto' de 01/01/2015" in textos[1]


@pytest.mark.parametrize(("sample", "tentativas"), [("single_page", 5), ("no_results", 1)])
@responses.activate(registry=OrderedRegistry)
def test_sem_repeticao_nao_ha_aviso_dela(sample, tentativas):
    _pesquisar("tjsp", sample)

    with warnings.catch_warnings():
        warnings.simplefilter("error", BuscaVaziaRepetidaWarning)
        jus.scraper("tjsp").cjpg("roubo", count_only=True, tentativas_no_zero=tentativas)
