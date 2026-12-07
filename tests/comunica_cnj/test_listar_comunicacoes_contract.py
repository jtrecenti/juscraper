"""Offline contract for ``ComunicaCNJScraper.listar_comunicacoes``.

Cada teste mocka o endpoint REST GET em
``https://comunicaapi.pje.jus.br/api/v1/comunicacao`` via
:mod:`responses` e valida tanto a querystring enviada (via
``query_param_matcher``) quanto o shape do DataFrame produzido. Os
samples vivem em ``tests/comunica_cnj/samples/listar_comunicacoes/`` e
sao gerados por ``python -m tests.fixtures.capture.comunica_cnj`` contra
a API real do CNJ.

A funcao ``build_listar_comunicacoes_params`` importada do modulo
``download`` e a unica fonte da verdade da querystring — capture, client
e contrato compartilham o mesmo builder, evitando drift silencioso
(``CONTRIBUTING.md`` > **Adding a new tribunal**, item 13, "Payload
builders públicos").
"""
from __future__ import annotations

import json
import warnings
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.aggregators.comunica_cnj.download import BASE_URL
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from tests._helpers import assert_unknown_kwarg_raises, load_sample
from tests.fixtures.capture.comunica_cnj import build_params as _params

LISTAR_COMUNICACOES_MIN_COLUMNS = {
    "numero_processo",
    "siglaTribunal",
    "texto",
    "link",
    "data_disponibilizacao",
}


def _add_page(sample_path: str, status: int = 200, **builder_kwargs) -> None:
    """Mocka uma chamada GET ao endpoint com os parametros gerados pelo builder."""
    params = _params(**builder_kwargs)
    # ``responses.matchers.query_param_matcher`` espera strings — a API
    # recebe ints serializados como strings na URL.
    params_str = {k: str(v) for k, v in params.items()}
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("comunica_cnj", sample_path),
        status=status,
        content_type="application/json",
        match=[query_param_matcher(params_str)],
    )


@responses.activate(registry=OrderedRegistry)
def test_listar_comunicacoes_typical_multi_page(mocker):
    """Duas requisicoes: page 1 e page 2 da mesma busca paginada."""
    mocker.patch("time.sleep")
    _add_page(
        "listar_comunicacoes/results_normal_page_01.json",
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=10,
    )
    _add_page(
        "listar_comunicacoes/results_normal_page_02.json",
        pesquisa="resolucao",
        pagina=2,
        itens_por_pagina=10,
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(
        pesquisa="resolucao",
        paginas=range(1, 3),
        itens_por_pagina=10,
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= LISTAR_COMUNICACOES_MIN_COLUMNS
    assert len(df) == 20


@responses.activate
def test_listar_comunicacoes_sem_a_pagina_1_nao_a_requisita(mocker):
    """O total vem em toda página: a menor pedida sai primeiro, e a 1, não pedida, não gasta requisição."""
    mocker.patch("time.sleep")
    _add_page(
        "listar_comunicacoes/results_normal_page_02.json",
        pesquisa="resolucao",
        pagina=2,
        itens_por_pagina=10,
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", paginas=[2], itens_por_pagina=10)

    assert len(responses.calls) == 1
    assert len(df) == 10


@responses.activate
def test_listar_comunicacoes_range_com_passo_pula_paginas(mocker):
    """``range(1, 4, 2)`` baixa as paginas 1 e 3; a 2, sem mock, falharia."""
    mocker.patch("time.sleep")
    _add_page(
        "listar_comunicacoes/results_normal_page_01.json",
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=10,
    )
    _add_page(
        "listar_comunicacoes/results_normal_page_02.json",
        pesquisa="resolucao",
        pagina=3,
        itens_por_pagina=10,
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(
        pesquisa="resolucao",
        paginas=range(1, 4, 2),
        itens_por_pagina=10,
    )

    assert len(responses.calls) == 2
    assert len(df) == 20


@responses.activate
def test_listar_comunicacoes_pagina_repetida_sai_uma_vez(mocker, caplog):
    """``[1, 1, 2000]``: a pagina 1 entra uma vez e a 2000, alem do total, vai ao log."""
    mocker.patch("time.sleep")
    _add_page(
        "listar_comunicacoes/results_normal_page_01.json",
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=10,
    )

    # ``count`` 10000 é o teto da API: a 2000 passa dele, e o teto é avisado.
    with caplog.at_level("WARNING", logger="juscraper.comunicacnj"), pytest.warns(UserWarning, match="teto"):
        df = jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao",
            paginas=[1, 1, 2000],
            itens_por_pagina=10,
        )

    assert len(responses.calls) == 1
    assert len(df) == 10
    assert "2000" in caplog.text


@responses.activate
def test_listar_comunicacoes_single_page(mocker):
    """``count <= itens_por_pagina`` -- so uma pagina e baixada."""
    mocker.patch("time.sleep")
    _add_page(
        "listar_comunicacoes/single_page.json",
        pesquisa="embargos infringentes",
        pagina=1,
        itens_por_pagina=100,
        data_disponibilizacao_inicio="2024-06-03",
        data_disponibilizacao_fim="2024-06-03",
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(
        pesquisa="embargos infringentes",
        data_disponibilizacao_inicio="2024-06-03",
        data_disponibilizacao_fim="2024-06-03",
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= LISTAR_COMUNICACOES_MIN_COLUMNS
    sample = json.loads(
        load_sample("comunica_cnj", "listar_comunicacoes/single_page.json")
    )
    assert len(df) == sample["count"]


@responses.activate
def test_listar_comunicacoes_no_results(mocker):
    """``items == []`` retorna DataFrame vazio, nao erro."""
    mocker.patch("time.sleep")
    _add_page(
        "listar_comunicacoes/no_results.json",
        pesquisa="juscraper_probe_zero_hits_xyzqwe",
        pagina=1,
        itens_por_pagina=100,
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(
        pesquisa="juscraper_probe_zero_hits_xyzqwe",
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@pytest.mark.parametrize(
    "kwargs", [{}, {"numero_processo": ""}, {"numero_processo": "abc"}, {"pesquisa": ""}, {"pesquisa": "   "}]
)
@responses.activate
def test_listar_comunicacoes_exige_pesquisa_ou_numero_processo(kwargs):
    """Sem termo nem número com dígitos, o schema recusa antes da rede.

    Um número sem dígitos iria à API como ``numeroProcesso=""``, e o termo só com
    espaços como ``texto=   ``: a API responde às duas como à consulta sem filtro
    (01/12/2026, ``count`` 10.000).
    """
    with pytest.raises(ValidationError, match="informe pesquisa, numero_processo ou os dois"):
        jus.scraper("comunica_cnj").listar_comunicacoes(**kwargs)

    assert len(responses.calls) == 0


def test_listar_comunicacoes_unknown_kwarg_raises_typeerror():
    """``extra='forbid'`` no schema + ``raise_on_extra_kwargs`` traduz
    kwarg desconhecido em ``TypeError`` amigavel."""
    assert_unknown_kwarg_raises(
        jus.scraper("comunica_cnj").listar_comunicacoes,
        "parametro_inventado",
        pesquisa="resolucao",
    )


@responses.activate
def test_listar_comunicacoes_legacy_itens_key_fallback(mocker):
    """A versao anterior da API usava ``itens`` (PT) em vez de ``items``
    (EN). O parser deve aceitar ambos. Cobre o bugfix mencionado no PR
    body: refs ``bdcdo/raspe#14``."""
    mocker.patch("time.sleep")
    legacy_body = {
        "status": "success",
        "message": "OK",
        "count": 1,
        "itens": [
            {
                "numero_processo": "0000001-23.2024.8.26.0000",
                "siglaTribunal": "TJSP",
                "texto": "[truncado]",
                "link": "https://example.test/comunicacao/1",
                "data_disponibilizacao": "2024-01-15",
            }
        ],
    }
    params = _params(pesquisa="legacy", pagina=1, itens_por_pagina=100)
    responses.add(
        responses.GET,
        BASE_URL,
        json=legacy_body,
        status=200,
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="legacy")

    assert len(df) == 1
    assert df.iloc[0]["numero_processo"] == "0000001-23.2024.8.26.0000"


# --- Conferência de cada resposta (CONTRIBUTING > Contagem de páginas e resultados em HTML) ---


def _add_corpo(body: str, **builder_kwargs) -> None:
    params = _params(**builder_kwargs)
    responses.add(
        responses.GET,
        BASE_URL,
        body=body,
        status=200,
        content_type="application/json",
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )


@responses.activate
def test_resposta_de_erro_com_200_levanta(mocker):
    """O corpo de erro da API (sample real, servido com 200) não vira busca vazia."""
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/erro_api.json", pesquisa="resolucao", pagina=1, itens_por_pagina=100)

    with pytest.raises(PaginaInesperadaError, match="não é a lista de comunicações") as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao")

    assert erro.value.pagina == 1
    # O endereço da resposta recusada vai no erro e na mensagem.
    assert erro.value.url is not None
    assert erro.value.url.startswith(BASE_URL)
    assert erro.value.url in str(erro.value)


@responses.activate
def test_corpo_que_nao_e_json_levanta(mocker):
    mocker.patch("time.sleep")
    _add_corpo("<html>manutenção</html>", pesquisa="resolucao", pagina=1, itens_por_pagina=100)

    with pytest.raises(PaginaInesperadaError, match="não é a lista de comunicações"):
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao")


@responses.activate
def test_contagem_ausente_levanta(mocker):
    """Sem ``count``, o total não é estimado: antes a falta virava ``ValueError`` genérico."""
    mocker.patch("time.sleep")
    sample = json.loads(load_sample("comunica_cnj", "listar_comunicacoes/single_page.json"))
    del sample["count"]
    _add_corpo(json.dumps(sample), pesquisa="embargos infringentes", pagina=1, itens_por_pagina=100)

    with pytest.raises(PaginaInesperadaError, match=r"^ComunicaCNJ: .*não traz a contagem") as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="embargos infringentes")

    assert erro.value.tribunal == "ComunicaCNJ"


@responses.activate
def test_pagina_de_erro_no_meio_levanta(mocker):
    """A página 2 com o corpo de erro não encurta a coleta em silêncio."""
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page("listar_comunicacoes/erro_api.json", pesquisa="resolucao", pagina=2, itens_por_pagina=10)

    with pytest.raises(ColetaParcialError, match="a página 2 falhou") as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", paginas=range(1, 3), itens_por_pagina=10)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert erro.value.__cause__.pagina == 2
    assert len(erro.value.resultado) == 10


@responses.activate
def test_pagina_vazia_dentro_do_total_levanta(mocker):
    """Busca de várias páginas de 10: a página 2 sem itens (sample real) é falha, não fim da busca.

    A página 1 é a de 10 itens da busca de várias páginas: ``single_page.json``,
    a página 1 da busca de ``single_page_page_02.json``, foi capturada com 100
    por página, e numa busca de várias páginas a página 1 tem de vir cheia.
    """
    mocker.patch("time.sleep")
    filtros: dict[str, Any] = {
        "pesquisa": "embargos infringentes",
        "itens_por_pagina": 10,
        "data_disponibilizacao_inicio": "2024-06-03",
        "data_disponibilizacao_fim": "2024-06-03",
    }
    _add_page("listar_comunicacoes/results_normal_page_01.json", pagina=1, **filtros)
    _add_page("listar_comunicacoes/single_page_page_02.json", pagina=2, **filtros)

    with pytest.raises(ColetaParcialError, match="deveria trazer comunicações") as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(paginas=[1, 2], **filtros)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert erro.value.__cause__.pagina == 2


@responses.activate
def test_pagina_que_repete_outra_levanta(mocker):
    """A API que ignora ``pagina`` e devolve a 1 de novo não duplica as linhas."""
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=2, itens_por_pagina=10)

    with pytest.raises(ColetaParcialError, match="repete os itens da página 1") as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", paginas=range(1, 3), itens_por_pagina=10)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)


@responses.activate
def test_listar_comunicacoes_falha_no_meio_levanta_coleta_parcial(mocker):
    """Antes, a falha da página 2 descartava a página 1 já baixada."""
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page(
        "listar_comunicacoes/results_normal_page_02.json",
        status=500,
        pesquisa="resolucao",
        pagina=2,
        itens_por_pagina=10,
    )
    scraper = jus.scraper("comunica_cnj")

    with pytest.raises(ColetaParcialError, match=r"^ComunicaCNJ: a página 2 falhou") as erro:
        scraper.listar_comunicacoes(pesquisa="resolucao", paginas=[1, 2], itens_por_pagina=10)

    so_a_1 = scraper.listar_comunicacoes(pesquisa="resolucao", paginas=[1], itens_por_pagina=10)
    pd.testing.assert_frame_equal(erro.value.resultado, so_a_1)


@responses.activate
def test_pagina_unica_vazia_com_contagem_positiva_levanta(mocker):
    """``count`` 40 com ``items`` vazio (sample real) numa busca de página única não vira busca vazia."""
    mocker.patch("time.sleep")
    filtros: dict[str, Any] = {
        "pesquisa": "embargos infringentes",
        "itens_por_pagina": 100,
        "data_disponibilizacao_inicio": "2024-06-03",
        "data_disponibilizacao_fim": "2024-06-03",
    }
    _add_page("listar_comunicacoes/single_page_page_02.json", pagina=1, **filtros)

    with pytest.raises(PaginaInesperadaError, match="deveria trazer comunicações"):
        jus.scraper("comunica_cnj").listar_comunicacoes(paginas=[1], **filtros)


# --- Decodificação única e teto da contagem (#812, pendências do #828) ---


@responses.activate
def test_cada_resposta_e_decodificada_uma_vez(mocker):
    """Antes, cada gancho chamava ``response.json()``: 7 vezes na página 1 e 4 em cada seguinte."""
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page("listar_comunicacoes/results_normal_page_02.json", pesquisa="resolucao", pagina=2, itens_por_pagina=10)
    decodificar = mocker.spy(requests.Response, "json")

    df = jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", paginas=[1, 2], itens_por_pagina=10)

    assert len(df) == 20
    assert decodificar.call_count == 2


@responses.activate
def test_contagem_no_teto_sem_auto_chunk_avisa(mocker):
    """``count`` 10000 (sample real) é o teto da API: ``auto_chunk=False`` avisa em vez de truncar em silêncio.

    A página 2 traz o corpo de erro (sample real) só para encerrar a coleta de
    1000 páginas logo no começo.
    """
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page("listar_comunicacoes/erro_api.json", pesquisa="resolucao", pagina=2, itens_por_pagina=10)

    with (
        pytest.warns(UserWarning, match=r"teto de 10000 resultados.*para na página 1000"),
        pytest.raises(ColetaParcialError),
    ):
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", itens_por_pagina=10, auto_chunk=False)


def _add_janela(sample: str, inicio: str, fim: str) -> None:
    _add_page(
        f"listar_comunicacoes/{sample}",
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=100,
        data_disponibilizacao_inicio=inicio,
        data_disponibilizacao_fim=fim,
    )


@responses.activate
def test_contagem_no_teto_divide_a_busca_por_data(mocker):
    """Com ``paginas=None``, a contagem no teto (sample real) divide a busca ao meio por data de disponibilização.

    Medido em 28/11/2026: as janelas de data dão o mesmo conjunto de
    comunicações que a coleta em sequência além do teto. As datas das janelas
    contêm as das comunicações de cada sample (2026-04-30 e 2024-06-03).
    """
    mocker.patch("time.sleep")
    _add_janela("results_normal_page_01.json", "2024-06-03", "2026-04-30")
    # A mais recente sai primeiro; a mais antiga traz a página única de 40 comunicações.
    _add_janela("no_results.json", "2025-05-18", "2026-04-30")
    _add_janela("single_page.json", "2024-06-03", "2025-05-17")

    # Os samples não somam 10000: o aviso de soma menor que a contagem também sai.
    with (
        pytest.warns(UserWarning, match="ComunicaCNJ: a busca tem pelo menos 10000 resultados.*termo amplo"),
        pytest.warns(UserWarning, match="janelas de data_disponibilizacao somaram 40"),
    ):
        df = jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao", data_disponibilizacao_inicio="2024-06-03", data_disponibilizacao_fim="2026-04-30"
        )

    assert len(df) == 40
    assert len(responses.calls) == 3


@responses.activate
def test_divisao_para_se_a_janela_traz_comunicacao_de_fora_dela(mocker):
    """A API que ignorasse o filtro de data dividiria até cada dia, baixando o teto em todos."""
    mocker.patch("time.sleep")
    _add_janela("results_normal_page_01.json", "2024-06-03", "2024-06-04")
    # A metade mais recente traz as mesmas comunicações, de 2026-04-30, fora dela.
    _add_janela("results_normal_page_01.json", "2024-06-04", "2024-06-04")

    with (
        pytest.warns(UserWarning, match="pelo menos 10000"),
        pytest.raises(RespostaInesperadaDaDivisaoError, match="trouxe um resultado de 2026-04-30"),
    ):
        jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao", data_disponibilizacao_inicio="2024-06-03", data_disponibilizacao_fim="2024-06-04"
        )

    assert len(responses.calls) == 2


@responses.activate
def test_pagina_pedida_alem_do_teto_avisa(mocker):
    """A página além dos 10000 resultados não é requisitada (vai para o log) e o teto é avisado."""
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)

    with pytest.warns(UserWarning, match="teto de 10000 resultados"):
        df = jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao", paginas=[1, 1001], itens_por_pagina=10
        )

    assert len(df) == 10
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize("paginas", [[1001, 1002], range(1500, 1503)])
def test_selecao_toda_alem_do_teto_le_a_contagem_na_pagina_1(mocker, caplog, paginas):
    """O salto direto além dos 10000 resultados dá HTTP 500 (medido em 28/11/2026): só a 1 é requisitada.

    Antes, a menor página pedida saía primeiro para ler o total, e a API
    respondia 500 depois das tentativas.
    """
    mocker.patch("time.sleep")
    _add_page("listar_comunicacoes/results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)

    with (
        caplog.at_level("WARNING", logger="juscraper.comunicacnj"),
        pytest.warns(UserWarning, match=r"ComunicaCNJ: a contagem parou no teto de 10000 resultados"),
    ):
        df = jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", paginas=paginas, itens_por_pagina=10)

    assert df.empty
    assert len(responses.calls) == 1
    assert "páginas" in caplog.text


@responses.activate
@pytest.mark.parametrize(
    ("sample", "paginas", "filtros"),
    [
        # Contagem no teto, seleção dentro dele.
        ("results_normal_page_01.json", [1], {"pesquisa": "resolucao", "itens_por_pagina": 10}),
        # Contagem abaixo do teto.
        (
            "single_page.json",
            None,
            {
                "pesquisa": "embargos infringentes",
                "itens_por_pagina": 100,
                "data_disponibilizacao_inicio": "2024-06-03",
                "data_disponibilizacao_fim": "2024-06-03",
            },
        ),
    ],
)
def test_sem_aviso_de_teto_quando_a_coleta_nao_passa_dele(mocker, sample, paginas, filtros):
    mocker.patch("time.sleep")
    _add_page(f"listar_comunicacoes/{sample}", pagina=1, **filtros)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        jus.scraper("comunica_cnj").listar_comunicacoes(paginas=paginas, **filtros)


@pytest.mark.parametrize("campo", ["data_disponibilizacao_inicio", "data_disponibilizacao_fim"])
@pytest.mark.parametrize("valor", ["abc", "", "31/02/2024"])
@responses.activate
def test_limite_de_data_ilegivel_sozinho_levanta_antes_da_rede(campo, valor):
    """O limite sozinho é conferido: o ilegível não vai à API, que o ignora ou responde HTTP 400."""
    with pytest.raises(ValueError, match=f"'{campo}' inválida"):
        jus.scraper("comunica_cnj").listar_comunicacoes("liminar", **{campo: valor})

    assert len(responses.calls) == 0


@responses.activate
def test_busca_abaixo_do_teto_com_auto_chunk_guarda_as_paginas_como_o_laco_comum(mocker):
    """Com ``paginas=None`` e ``auto_chunk``, a busca que cabe no teto não é dividida e segue a regra do laço comum.

    Antes, a falha da página 2 subia crua e perdia a página 1. A contagem do
    sample real (10000, o teto) vai a 30 para a busca caber nele.
    """
    mocker.patch("time.sleep")
    pagina_1 = json.loads(load_sample("comunica_cnj", "listar_comunicacoes/results_normal_page_01.json"))
    pagina_1["count"] = 30

    def params(pagina: int) -> dict[str, str]:
        filtros = _params(pesquisa="resolucao", pagina=pagina, itens_por_pagina=10)
        return {chave: str(valor) for chave, valor in filtros.items()}

    responses.add(responses.GET, BASE_URL, json=pagina_1, match=[query_param_matcher(params(1))])
    responses.add(responses.GET, BASE_URL, status=500, match=[query_param_matcher(params(2))])

    with pytest.raises(ColetaParcialError, match=r"^ComunicaCNJ: a página 2 falhou") as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", itens_por_pagina=10)

    assert "faltam as páginas [2, 3], que podem ser pedidas de novo com paginas=." in str(erro.value)
    assert erro.value.falhas == [(None, None, erro.value.__cause__)]
    assert len(erro.value.resultado) == 10
