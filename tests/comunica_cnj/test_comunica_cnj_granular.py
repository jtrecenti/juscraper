"""Detalhes do ComunicaCNJ que os contratos de ``listar_comunicacoes`` não conferiam.

Vieram do teste de mutação (CONTRIBUTING.md > Teste de mutação): a leitura do
``items`` com o ``itens`` antigo, a normalização do ``texto``, o repasse de
``verbose``, ``sleep_time`` e ``politica`` e o início da divisão por data sem
data inicial.
"""
from __future__ import annotations

import copy
import json
import logging
import re
from typing import Any, cast

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.aggregators.comunica_cnj.client import PISO_DATA_DISPONIBILIZACAO, ComunicaCNJScraper
from juscraper.aggregators.comunica_cnj.download import BASE_URL, build_listar_comunicacoes_params
from juscraper.aggregators.comunica_cnj.parse import ler_resposta, parse_items
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.parse_utils import normalizar_texto
from tests._helpers import load_sample, params_enviados, timeout_enviado


def _sample(nome: str) -> dict:
    return cast(dict, json.loads(load_sample("comunica_cnj", f"listar_comunicacoes/{nome}")))


def _resposta(corpo: dict) -> requests.Response:
    resposta = requests.Response()
    resposta.status_code = 200
    resposta._content = json.dumps(corpo).encode()  # noqa: SLF001 - Response sem rede, só com o corpo
    return resposta


def _add_page(sample: str, **builder_kwargs) -> None:
    params = build_listar_comunicacoes_params(**builder_kwargs)
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("comunica_cnj", f"listar_comunicacoes/{sample}"),
        status=200,
        content_type="application/json",
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )


# --- parse ---


def test_ler_resposta_prioriza_items_sobre_itens():
    """Com as duas chaves, vale ``items``; o ``itens`` antigo só entra quando ``items`` falta."""
    corpo = {"count": 1, "items": [{"id": 1}], "itens": [{"id": 2}]}

    assert cast(dict, ler_resposta(_resposta(corpo)))["items"] == [{"id": 1}]


def test_parse_items_normaliza_o_texto_em_copias():
    r"""O ``texto`` do sample real traz ``\xa0`` e ``\r\n``: sai normalizado, e a resposta lida não muda."""
    dados = _sample("single_page.json")
    original = copy.deepcopy(dados)

    itens = parse_items(dados)

    assert [item["texto"] for item in itens] == [normalizar_texto(item["texto"]) for item in original["items"]]
    assert any(item["texto"] != bruto["texto"] for item, bruto in zip(itens, original["items"], strict=True))
    assert [{k: v for k, v in item.items() if k != "texto"} for item in itens] == [
        {k: v for k, v in item.items() if k != "texto"} for item in original["items"]
    ]
    assert dados == original


def test_parse_items_mantem_o_item_sem_texto():
    item = {"id": 7, "numero_processo": "00000012320248260000"}

    assert parse_items({"count": 1, "items": [item]}) == [item]


# --- cliente ---


@responses.activate
def test_verbose_registra_o_total_no_log(mocker, caplog):
    """O nível de log chega ao cliente: com ``verbose`` (default 1), o total vai para o log; com 0, não."""
    mocker.patch("time.sleep")
    filtros = {
        "pesquisa": "embargos infringentes",
        "data_disponibilizacao_inicio": "2024-06-03",
        "data_disponibilizacao_fim": "2024-06-03",
    }
    _add_page("single_page.json", pagina=1, **filtros)
    _add_page("single_page.json", pagina=1, **filtros)

    with caplog.at_level(logging.INFO, logger="juscraper.aggregators.comunica_cnj.client"):
        jus.scraper("comunica_cnj").listar_comunicacoes(paginas=[1], **filtros)
        assert "ComunicaCNJ: 40 resultados em 1 paginas." in caplog.messages
        caplog.clear()
        jus.scraper("comunica_cnj", verbose=0).listar_comunicacoes(paginas=[1], **filtros)
        assert not any("resultados em" in mensagem for mensagem in caplog.messages)


@responses.activate(registry=OrderedRegistry)
def test_sleep_time_default_espera_entre_as_paginas(mocker):
    """Default 0,5 s antes de cada página depois da primeira, como diz a docstring."""
    dormir = mocker.patch("time.sleep")
    _add_page("results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page("results_normal_page_02.json", pesquisa="resolucao", pagina=2, itens_por_pagina=10)

    ComunicaCNJScraper().listar_comunicacoes(pesquisa="resolucao", paginas=[1, 2], itens_por_pagina=10)

    dormir.assert_called_once_with(0.5)


@responses.activate
def test_politica_chega_a_requisicao_da_listagem(mocker):
    mocker.patch("time.sleep")
    _add_page("results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)

    ComunicaCNJScraper(politica={"listagem": {"timeout": 7}}).listar_comunicacoes(
        pesquisa="resolucao", paginas=[1], itens_por_pagina=10
    )

    assert timeout_enviado(responses.calls[0].request) == 7


@responses.activate
def test_ultima_pagina_do_teto_e_requisitada_direto(mocker):
    """A página 1000 de 10 itens fecha os 10000: ela mesma traz o total, sem passar pela página 1."""
    mocker.patch("time.sleep")
    _add_page("results_normal_page_02.json", pesquisa="resolucao", pagina=1000, itens_por_pagina=10)

    df = jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", paginas=[1000], itens_por_pagina=10)

    assert len(df) == 10
    assert len(responses.calls) == 1


@responses.activate
def test_divisao_sem_data_inicial_comeca_no_piso(mocker):
    """Sem data inicial, a busca no teto é dividida a partir de 01/01/2000; o fim aberto vai até hoje."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, BASE_URL, json=_sample("results_normal_page_01.json"))
    responses.add(responses.GET, BASE_URL, json=_sample("no_results.json"))

    with (
        pytest.warns(UserWarning, match="pelo menos 10000"),
        pytest.warns(UserWarning, match="janelas de data_disponibilizacao somaram 0"),
    ):
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao")

    primeira, *janelas = [params_enviados(chamada.request) for chamada in responses.calls]
    assert "dataDisponibilizacaoInicio" not in primeira
    assert janelas
    assert min(janela["dataDisponibilizacaoInicio"] for janela in janelas) == PISO_DATA_DISPONIBILIZACAO.isoformat()


@responses.activate
def test_falha_depois_da_divisao_devolve_as_comunicacoes_ja_baixadas(mocker):
    """A janela mais antiga falha: o ``ColetaParcialError`` traz, como DataFrame, as 10 da mais recente."""
    dormir = mocker.patch("time.sleep")
    filtros: dict[str, Any] = {"pesquisa": "resolucao", "pagina": 1, "itens_por_pagina": 100}
    _add_page(
        "results_normal_page_01.json",
        data_disponibilizacao_inicio="2024-06-03",
        data_disponibilizacao_fim="2026-04-30",
        **filtros,
    )
    # As 10 comunicações do sample real são de 2026-04-30; a contagem fica nelas, abaixo do teto.
    recente = {**_sample("results_normal_page_01.json"), "count": 10}
    params = build_listar_comunicacoes_params(
        data_disponibilizacao_inicio="2025-05-18", data_disponibilizacao_fim="2026-04-30", **filtros
    )
    responses.add(
        responses.GET,
        BASE_URL,
        json=recente,
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )
    _add_page(
        "erro_api.json",
        data_disponibilizacao_inicio="2024-06-03",
        data_disponibilizacao_fim="2025-05-17",
        **filtros,
    )

    with pytest.warns(UserWarning, match="pelo menos 10000"), pytest.raises(ColetaParcialError) as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao", data_disponibilizacao_inicio="2024-06-03", data_disponibilizacao_fim="2026-04-30"
        )

    assert isinstance(erro.value.resultado, pd.DataFrame)
    assert len(erro.value.resultado) == 10
    # Entre as janelas, a espera completa os 0,5 s do default.
    assert dormir.called
    assert all(0 < chamada.args[0] <= 0.5 for chamada in dormir.call_args_list)


def test_kwarg_com_erro_de_digitacao_sugere_o_filtro_do_schema():
    with pytest.raises(
        TypeError,
        match=r"^ComunicaCNJScraper\.listar_comunicacoes\(\) got unexpected keyword argument\(s\): "
        r"'itens_por_pagin' \(você quis dizer 'itens_por_pagina'\?\)",
    ):
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="resolucao", itens_por_pagin=10)


def test_sem_pesquisa_nem_numero_a_mensagem_cita_o_metodo():
    mensagem = "ComunicaCNJScraper.listar_comunicacoes(): informe pesquisa, numero_processo ou os dois."

    with pytest.raises(ValueError, match=f"^{re.escape(mensagem)}$"):
        jus.scraper("comunica_cnj").listar_comunicacoes()


@responses.activate
def test_contagem_menor_que_a_pagina_levanta_com_o_nome_do_agregador(mocker):
    """``count`` 5 com as 40 comunicações do sample real: a contagem não é desta busca."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, BASE_URL, json={**_sample("single_page.json"), "count": 5})

    with pytest.raises(
        PaginaInesperadaError, match=r"^ComunicaCNJ: a página lida traz 40 resultado\(s\), mas a contagem diz 5"
    ) as erro:
        jus.scraper("comunica_cnj").listar_comunicacoes(pesquisa="embargos infringentes", paginas=[1])

    assert erro.value.tribunal == "ComunicaCNJ"
