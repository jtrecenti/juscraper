"""Detalhes do ComunicaCNJ que os contratos de ``listar_comunicacoes`` não conferiam.

Vieram do teste de mutação (``scripts/mutacao.py``): a leitura do
``items`` com o ``itens`` antigo, a normalização do ``texto``, o repasse de
``sleep_time`` e ``politica``, o total no log e o início da divisão por data sem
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
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.aggregators.comunica_cnj.client import PISO_DATA_DISPONIBILIZACAO, ComunicaCNJScraper
from juscraper.aggregators.comunica_cnj.download import BASE_URL
from juscraper.aggregators.comunica_cnj.parse import ler_resposta, parse_items
from juscraper.common.cnj import format_cnj
from juscraper.common.texto import normalizar_texto
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._helpers import (
    assert_unknown_kwarg_raises,
    load_sample,
    params_enviados,
    relogio_do_intervalo,
    resposta_falsa,
    timeout_enviado,
)
from tests.comunica_cnj._listar_comunicacoes_contract import _add_corpo
from tests.comunica_cnj._listar_comunicacoes_contract import _add_page as _add_sample


def _sample(nome: str) -> dict:
    return cast(dict, json.loads(load_sample("comunica_cnj", f"listar_comunicacoes/{nome}")))


def _add_page(sample: str, **builder_kwargs) -> None:
    _add_sample(f"listar_comunicacoes/{sample}", **builder_kwargs)


# --- parse ---


def test_ler_resposta_prioriza_items_sobre_itens():
    """Com as duas chaves, vale ``items``; o ``itens`` antigo só entra quando ``items`` falta."""
    corpo = {"count": 1, "items": [{"id": 1}], "itens": [{"id": 2}]}

    assert cast(dict, ler_resposta(resposta_falsa(json.dumps(corpo))))["items"] == [{"id": 1}]


_RENOMEADAS = {"numero_processo": "processo", "nomeClasse": "classe", "nomeOrgao": "orgao_julgador"}


def test_parse_items_le_o_texto_e_o_numero_em_copias():
    r"""O sample real traz ``texto`` com ``\xa0`` e ``\r\n`` e o número só com dígitos; a resposta lida não muda.

    O número, a classe e o órgão saem com os nomes das buscas dos tribunais (#12).
    """
    dados = _sample("single_page.json")
    original = copy.deepcopy(dados)

    itens = parse_items(dados)

    assert [item.pop("processo") for item in itens] == [
        format_cnj(bruto["numero_processo"]) for bruto in original["items"]
    ]
    assert itens == [
        {
            **{_RENOMEADAS.get(chave, chave): valor for chave, valor in bruto.items() if chave != "numero_processo"},
            "texto": normalizar_texto(bruto["texto"]),
        }
        for bruto in original["items"]
    ]
    assert all({"classe", "orgao_julgador"} <= set(item) for item in itens)
    assert any(item["texto"] != bruto["texto"] for item, bruto in zip(itens, original["items"], strict=True))
    assert dados == original


def test_parse_items_mantem_o_item_sem_texto():
    item = {"id": 7, "numero_processo": "00000012320248260000"}

    assert parse_items({"count": 1, "items": [item]}) == [{"id": 7, "processo": "0000001-23.2024.8.26.0000"}]


@pytest.mark.parametrize("numero", ["0000001-23.2024.8.26.0000", "396/2007", "", None])
def test_parse_items_mantem_o_numero_ja_formatado_ou_sem_20_digitos(numero):
    assert parse_items({"count": 1, "items": [{"id": 7, "numero_processo": numero}]}) == [{"id": 7, "processo": numero}]


# --- cliente ---


@responses.activate
def test_total_vai_para_o_log_e_o_nivel_do_logging_o_silencia(mocker, caplog):
    """O total sai em INFO; quem quer silêncio sobe o nível do logger ``juscraper``."""
    mocker.patch("time.sleep")
    filtros = {
        "pesquisa": "embargos infringentes",
        "data_disponibilizacao_inicio": "2024-06-03",
        "data_disponibilizacao_fim": "2024-06-03",
    }
    _add_page("single_page.json", pagina=1, **filtros)

    with caplog.at_level(logging.INFO, logger="juscraper.aggregators.comunica_cnj.client"):
        jus.scraper("comunica_cnj").listar_comunicacoes(paginas=[1], **filtros)
        assert "ComunicaCNJ: 40 resultados em 1 paginas." in caplog.messages
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="juscraper"):
        jus.scraper("comunica_cnj").listar_comunicacoes(paginas=[1], **filtros)
        assert not any("resultados em" in mensagem for mensagem in caplog.messages)


@responses.activate(registry=OrderedRegistry)
def test_sleep_time_default_espera_entre_as_paginas(mocker):
    """Default 0,5 s antes de cada página depois da primeira, como diz a docstring."""
    pausas = relogio_do_intervalo(mocker)
    _add_page("results_normal_page_01.json", pesquisa="resolucao", pagina=1, itens_por_pagina=10)
    _add_page("results_normal_page_02.json", pesquisa="resolucao", pagina=2, itens_por_pagina=10)

    ComunicaCNJScraper().listar_comunicacoes(pesquisa="resolucao", paginas=[1, 2], itens_por_pagina=10)

    assert pausas == [0.5]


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
    _add_corpo(
        json.dumps(recente),
        data_disponibilizacao_inicio="2025-05-18",
        data_disponibilizacao_fim="2026-04-30",
        **filtros,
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
    assert_unknown_kwarg_raises(
        jus.scraper("comunica_cnj").listar_comunicacoes,
        "itens_por_pagin",
        rotulo="ComunicaCNJScraper.listar_comunicacoes()",
        sugestao="itens_por_pagina",
        pesquisa="resolucao",
    )


def test_sem_pesquisa_nem_numero_a_mensagem_cita_o_metodo():
    mensagem = "ComunicaCNJScraper.listar_comunicacoes(): informe pesquisa, numero_processo ou os dois."

    with pytest.raises(ValidationError, match=re.escape(mensagem)):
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
