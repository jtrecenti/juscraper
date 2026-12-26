"""Filters propagation for ``ComunicaCNJScraper.listar_comunicacoes``.

Confirma que cada filtro aceito pelo schema chega como parametro de
querystring no GET ao endpoint, no nome canonico esperado pela API
(``texto``, ``itensPorPagina``, ``pagina``, ``dataDisponibilizacaoInicio``,
``dataDisponibilizacaoFim``). Cobre tambem:

- conversao automatica de datas em ``DD/MM/YYYY`` para ISO ``YYYY-MM-DD``
  via ``converter_intervalo_usuario`` (``docs/api-conventions.md`` > **Filtros de data** >
  **Formatos aceitos**);
- validacao de intervalo de datas (``inicio > fim``) via
  ``validate_intervalo_datas`` antes de qualquer requisicao;
- recusa dos nomes genericos ``data_inicio``/``data_fim`` (o schema
  usa ``data_disponibilizacao_inicio``/``_fim``, que dizem qual data e
  filtrada).
"""
from __future__ import annotations

import warnings
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.aggregators.comunica_cnj.download import BASE_URL
from juscraper.aggregators.comunica_cnj.schemas import InputListarComunicacoesComunicaCNJ
from tests._helpers import assert_unknown_kwarg_raises, load_sample, params_enviados
from tests._listas_de_opcoes import buscas_feitas, registrar_listas
from tests.fixtures.capture.comunica_cnj import build_params as _params


@responses.activate
def test_listar_comunicacoes_all_filters_land_in_querystring(mocker):
    """Todos os filtros chegam simultaneamente à querystring.

    São eles ``texto``, ``pagina``, ``itensPorPagina``,
    ``dataDisponibilizacaoInicio`` e ``dataDisponibilizacaoFim``.
    """
    mocker.patch("time.sleep")
    params = _params(
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=50,
        data_disponibilizacao_inicio="2024-01-01",
        data_disponibilizacao_fim="2024-01-31",
    )
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("comunica_cnj", "listar_comunicacoes/single_page.json"),
        status=200,
        content_type="application/json",
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(
        pesquisa="resolucao",
        itens_por_pagina=50,
        data_disponibilizacao_inicio="2024-01-01",
        data_disponibilizacao_fim="2024-01-31",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de parametro da API ficam pinados aqui.
    assert params_enviados(responses.calls[0].request) == {
        "itensPorPagina": "50",
        "pagina": "1",
        "texto": "resolucao",
        "dataDisponibilizacaoInicio": "2024-01-01",
        "dataDisponibilizacaoFim": "2024-01-31",
    }


@responses.activate
def test_listar_comunicacoes_aceita_data_em_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` sao convertidas para ISO antes do GET.

    Cobre a integracao do ``converter_intervalo_usuario`` com o schema.
    """
    mocker.patch("time.sleep")
    params = _params(
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=1000,
        data_disponibilizacao_inicio="2024-01-01",
        data_disponibilizacao_fim="2024-01-31",
    )
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("comunica_cnj", "listar_comunicacoes/single_page.json"),
        status=200,
        content_type="application/json",
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )

    df = jus.scraper("comunica_cnj").listar_comunicacoes(
        pesquisa="resolucao",
        data_disponibilizacao_inicio="01/01/2024",
        data_disponibilizacao_fim="31/01/2024",
    )

    assert isinstance(df, pd.DataFrame)


def test_listar_comunicacoes_intervalo_invertido_levanta_valueerror():
    """Intervalo invertido levanta ``ValueError`` antes de qualquer requisicao HTTP.

    ``data_disponibilizacao_inicio > data_disponibilizacao_fim`` e recusado
    por ``validate_intervalo_datas``.
    """
    with pytest.raises(ValueError, match="é posterior a 'data_disponibilizacao_fim'"):
        jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao",
            data_disponibilizacao_inicio="2024-12-31",
            data_disponibilizacao_fim="2024-01-01",
        )


def test_listar_comunicacoes_data_inicio_e_kwarg_desconhecido():
    """``data_inicio`` (sem prefixo) nao e aceito.

    O nome canonico do schema e ``data_disponibilizacao_inicio``, e o
    generico levanta ``TypeError`` em vez de virar filtro de outra data.
    """
    assert_unknown_kwarg_raises(
        jus.scraper("comunica_cnj").listar_comunicacoes,
        "data_inicio",
        valor="2024-01-01",
        pesquisa="resolucao",
    )


def test_listar_comunicacoes_itens_por_pagina_acima_do_cap():
    """``itens_por_pagina`` acima de 1000 e rejeitado pelo schema antes da requisicao.

    A API atendeu 1000 em 25/12/2026, com 19,5 MB; acima disso nao foi medido.
    """
    with pytest.raises(ValidationError, match="less than or equal to 1000"):
        jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao",
            itens_por_pagina=1001,
        )


def test_listar_comunicacoes_itens_por_pagina_zero():
    """``itens_por_pagina=0`` e rejeitado pelo schema (``ge=5``)."""
    with pytest.raises(ValidationError):
        jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao",
            itens_por_pagina=0,
        )


@pytest.mark.parametrize("itens", [1, 2, 3, 4])
def test_listar_comunicacoes_itens_por_pagina_abaixo_do_minimo(itens):
    """O schema recusa de 1 a 4 itens por pagina antes da requisicao.

    A API serve 5 itens por pagina quando se pede de 1 a 4 (medido em
    29/11/2026).
    """
    with pytest.raises(ValidationError, match="greater than or equal to 5"):
        jus.scraper("comunica_cnj").listar_comunicacoes(
            pesquisa="resolucao",
            itens_por_pagina=itens,
        )


def test_listar_comunicacoes_itens_por_pagina_no_minimo():
    """``itens_por_pagina=5``, o menor tamanho que a API atende, e aceito."""
    inp = InputListarComunicacoesComunicaCNJ(pesquisa="resolucao", itens_por_pagina=5)
    assert inp.itens_por_pagina == 5


# ---------------------------------------------------------------------------
# Filtro por número de processo
# ---------------------------------------------------------------------------

CNJ_FORMATADO = "0000001-11.2024.8.26.0100"
CNJ_DIGITOS = "00000011120248260100"


def _mock_pagina_unica(params: dict) -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("comunica_cnj", "listar_comunicacoes/single_page.json"),
        status=200,
        content_type="application/json",
        match=[query_param_matcher({k: str(v) for k, v in params.items()})],
    )


@responses.activate
def test_numero_processo_sozinho_vai_como_numeroProcesso_sem_texto(mocker):
    """O termo livre não acha o processo pelo número; a API filtra por ``numeroProcesso``."""
    mocker.patch("time.sleep")
    _mock_pagina_unica({"itensPorPagina": 1000, "pagina": 1, "numeroProcesso": CNJ_DIGITOS})

    df = jus.scraper("comunica_cnj").listar_comunicacoes(numero_processo=CNJ_FORMATADO)

    assert isinstance(df, pd.DataFrame)
    assert len(responses.calls) >= 1


@responses.activate
def test_numero_processo_e_pesquisa_juntos(mocker):
    mocker.patch("time.sleep")
    _mock_pagina_unica({
        "itensPorPagina": 1000, "pagina": 1, "texto": "liminar", "numeroProcesso": CNJ_DIGITOS,
    })

    jus.scraper("comunica_cnj").listar_comunicacoes("liminar", numero_processo=CNJ_DIGITOS)

    assert len(responses.calls) >= 1


@responses.activate
def test_sigla_tribunal_vai_como_siglaTribunal(mocker):
    """Conferido ao vivo em 22/12/2026: ``siglaTribunal=TRT2`` só traz itens do TRT2."""
    mocker.patch("time.sleep")
    registrar_listas("comunica_cnj")
    _mock_pagina_unica({"itensPorPagina": 1000, "pagina": 1, "texto": "liminar", "siglaTribunal": "TRT2"})

    jus.scraper("comunica_cnj").listar_comunicacoes("liminar", sigla_tribunal=" TRT2 ")

    assert len(buscas_feitas()) >= 1


def test_sigla_tribunal_nao_dispensa_pesquisa_nem_numero():
    with pytest.raises(ValidationError, match="informe pesquisa, numero_processo ou os dois"):
        jus.scraper("comunica_cnj").listar_comunicacoes(sigla_tribunal="TRT2")


@pytest.mark.parametrize("sigla", ["", "   "])
def test_sigla_tribunal_vazia_e_recusada(sigla):
    with pytest.raises(ValidationError, match="sigla_tribunal"):
        jus.scraper("comunica_cnj").listar_comunicacoes("liminar", sigla_tribunal=sigla)


def test_build_params_omite_sigla_tribunal_ausente():
    assert "siglaTribunal" not in _params(pagina=1, pesquisa="liminar")


def test_build_params_omite_texto_sem_pesquisa():
    params = _params(pagina=2, numero_processo=CNJ_FORMATADO)

    assert params == {"itensPorPagina": 1000, "pagina": 2, "numeroProcesso": CNJ_DIGITOS}


@pytest.mark.parametrize(
    ("filtro", "parametro"),
    [
        ("data_disponibilizacao_inicio", "dataDisponibilizacaoInicio"),
        ("data_disponibilizacao_fim", "dataDisponibilizacaoFim"),
    ],
)
@responses.activate
def test_limite_de_data_sozinho_vai_sem_o_outro(mocker, filtro, parametro):
    """A API aceita cada limite sozinho (integração): o client não preenche o outro nem avisa."""
    mocker.patch("time.sleep")
    _mock_pagina_unica({"itensPorPagina": 1000, "pagina": 1, "texto": "liminar", parametro: "2024-06-03"})

    filtros: dict[str, Any] = {filtro: "03/06/2024"}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        jus.scraper("comunica_cnj").listar_comunicacoes("liminar", **filtros)

    assert len(responses.calls) == 1
