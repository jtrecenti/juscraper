"""Contratos offline de ``listar_diario``: o pedido, a leitura, as páginas e a retomada."""
from __future__ import annotations

import functools
import json
from datetime import date, datetime

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, InvalidJSONResponseError, PaginaInesperadaError
from juscraper.courts.tjsc.diario import BUSCA_URL, COLUNAS_DIARIO
from tests._helpers import load_sample_bytes, params_enviados

TURMAS = {"edicao": 3074, "caderno": "caderno jurisdicional das turmas de recursos e de uniformizacao"}


@pytest.fixture
def tjsc():
    return jus.scraper("tjsc", sleep_time=0)


def _add(sample: str, **params: str) -> None:
    responses.add(
        responses.GET, BUSCA_URL, body=load_sample_bytes("tjsc", f"listar_diario/{sample}.json"),
        content_type="application/json",
        match=[responses.matchers.query_param_matcher(params, strict_match=False)] if params else [],
    )


def _enviados(indice: int = 0) -> dict:
    return params_enviados(responses.calls[indice].request)


@pytest.fixture
def turmas():
    for pagina in (1, 2):
        _add(f"results_normal_page_0{pagina}", pg=str(pagina))


@responses.activate
def test_o_pedido_leva_todos_os_filtros(tjsc):
    _add("no_results")

    df = tjsc.listar_diario(
        '"voo cancelado" bagagem', edicao=3074,
        caderno=["caderno unico", "Caderno Jurisdicional do Tribunal de Justiça"],
        data_disponibilizacao_inicio="2015-01-01", data_disponibilizacao_fim=date(2016, 12, 31),
    )

    assert _enviados() == {
        "q": '"voo cancelado" bagagem', "frase": "", "ou": "", "not": "", "pg": "1", "ps": "20",
        "sort": "Data de Disponibilização",
        "filtros": ["caderno:Caderno Único", "caderno:Caderno Jurisdicional do Tribunal de Justiça", "edicao:3074"],
        "dtIni": "01/01/2015", "dtFim": "31/12/2016",
    }
    assert df.empty
    assert df.columns.tolist() == COLUNAS_DIARIO


@responses.activate
def test_sem_termo_nem_filtro_nao_manda_filtro(tjsc):
    _add("no_results")

    tjsc.listar_diario()

    enviados = _enviados()
    assert enviados["q"] == ""
    assert not {"filtros", "dtIni", "dtFim"} & set(enviados)


@pytest.mark.usefixtures("turmas")
@responses.activate
def test_uma_linha_por_pagina_do_diario_em_dois_pedidos(tjsc):
    df = tjsc.listar_diario(**TURMAS)

    assert len(responses.calls) == 2
    assert df["pagina"].tolist() == list(range(1, 31))
    assert df["id_pagina"].is_unique
    linha = df.iloc[20]
    assert linha["id_pagina"] == "3074_2_21"
    assert linha["edicao"] == 3074
    assert linha["caderno"] == "Caderno Jurisdicional das Turmas de Recursos e de Uniformização"
    assert linha["data_disponibilizacao"] == date(2019, 6, 4)
    # 17h em UTC são 14h em Brasília.
    assert linha["data_hora_disponibilizacao"].hour == 14
    assert linha["texto"].startswith("Poder Judiciário de Santa Catarina | Diário da Justiça Eletrônico n. 3074")
    assert linha["url"] == (
        "https://busca.tjsc.jus.br/dje-consulta/rest/diario/pagina?edicao=3074&cdCaderno=2&pagina=21"
    )


@responses.activate
def test_edicao_antiga_sai_a_meia_noite_do_dia_impresso(tjsc):
    _add("single_page")

    df = tjsc.listar_diario('"tribunal pleno" expediente', edicao=21)

    assert df["data_disponibilizacao"].tolist() == [date(2006, 7, 31)] * 2
    assert df["data_hora_disponibilizacao"].iloc[0] == datetime.fromisoformat("2006-07-31T00:00:00")


@responses.activate
def test_pagina_alem_do_total_sai_vazia(tjsc):
    _add("pagina_alem_do_total")

    assert tjsc.listar_diario(paginas=[3], **TURMAS).empty
    assert len(responses.calls) == 1


@pytest.mark.parametrize("filtro", [{"caderno": "Caderno das Comarcas"}, {"edicao": 0}, {"frase": "dano moral"}])
@responses.activate
def test_filtro_invalido_levanta_sem_pedido(tjsc, filtro):
    with pytest.raises((ValidationError, TypeError)):
        tjsc.listar_diario("dano", **filtro)
    assert not responses.calls


@pytest.mark.usefixtures("turmas")
@responses.activate
def test_retomada_da_a_mesma_tabela_sem_pedido_novo(tjsc, tmp_path):
    listar = functools.partial(tjsc.listar_diario, **TURMAS)
    sem_pasta = listar()
    na_pasta = listar(retomada=tmp_path)
    pedidos = len(responses.calls)

    de_novo = listar(retomada=tmp_path)

    pd.testing.assert_frame_equal(na_pasta, sem_pasta)
    pd.testing.assert_frame_equal(de_novo, sem_pasta)
    assert len(responses.calls) == pedidos == 4
    assert "dtFim" not in _enviados(2)


@responses.activate
def test_retomada_sem_periodo_nem_edicao_fixa_o_fim(tjsc, tmp_path):
    """Sem o fim fixo, cada edição nova mudaria o total, e as páginas gravadas sairiam da pasta."""
    _add("no_results")

    with pytest.warns(UserWarning, match="'data_disponibilizacao_fim' não foi informada"):
        tjsc.listar_diario("juscraperxyzqwe", retomada=tmp_path)

    enviados = _enviados()
    assert enviados["dtIni"] == "03/07/2006"
    assert enviados["dtFim"]


@pytest.mark.parametrize("integra", [None, "  "])
@responses.activate
def test_pagina_sem_texto_sai_com_o_texto_vazio(tjsc, integra):
    dados = json.loads(load_sample_bytes("tjsc", "listar_diario/single_page.json"))
    dados["resultados"][0]["documento"]["integra"] = integra
    responses.add(responses.GET, BUSCA_URL, json=dados)

    assert tjsc.listar_diario(edicao=21)["texto"].isna().tolist() == [True, False]


@responses.activate
def test_falha_na_segunda_pagina_entrega_a_primeira(tjsc):
    _add("results_normal_page_01", pg="1")
    responses.add(responses.GET, BUSCA_URL, status=404)

    with pytest.raises(ColetaParcialError) as erro:
        tjsc.listar_diario(**TURMAS)

    assert len(erro.value.resultado) == 20


@responses.activate
def test_resposta_sem_a_contagem_levanta(tjsc):
    responses.add(responses.GET, BUSCA_URL, json={"resultados": []})

    with pytest.raises(PaginaInesperadaError):
        tjsc.listar_diario("dano")


@responses.activate
def test_lista_no_lugar_do_objeto_levanta(tjsc):
    responses.add(responses.GET, BUSCA_URL, json=[])

    with pytest.raises(InvalidJSONResponseError):
        tjsc.listar_diario("dano")
