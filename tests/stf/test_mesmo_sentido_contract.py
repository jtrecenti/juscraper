"""A linha do STF que vale por várias decisões: ``n_decisoes``, ``processos_mesmo_sentido`` e o aviso."""
from __future__ import annotations

import json
import warnings
from copy import deepcopy
from typing import Any

import pytest

import juscraper as jus
from juscraper.courts.stf.exceptions import LinhaComVariasDecisoesWarning
from juscraper.courts.stf.parse import (
    avisar_linhas_com_varias_decisoes,
    com_decisoes_da_linha,
    parse_decisoes,
    tabela_de_decisoes,
)
from tests._helpers import load_sample

DECISAO = "documental_decisao_mesmo_sentido_lista_texto"
ACORDAO = "documental_acordao_mesmo_sentido_lista_texto"


def _resposta(nome: str) -> Any:
    return json.loads(load_sample("stf", f"listar_decisoes/{nome}.json"))


def _tabela(nome: str, **campos: object) -> Any:
    linhas = parse_decisoes([_resposta(nome)])
    linhas[0].update(campos)
    return tabela_de_decisoes(linhas)


def test_a_linha_traz_os_processos_da_lista():
    """No sample real, a Rcl 63941 traz a Rcl 64425 na lista, e as demais linhas valem por uma decisão."""
    df = _tabela("results_normal_page_02").set_index("processo")

    assert df.loc["Rcl 63941", "n_decisoes"] == 2
    assert df.loc["Rcl 63941", "processos_mesmo_sentido"] == ["Rcl 64425"]
    demais = df.drop(index="Rcl 63941")
    assert set(demais["n_decisoes"]) == {1}
    assert all(lista == [] for lista in demais["processos_mesmo_sentido"])


@pytest.mark.parametrize(
    ("texto", "processos"),
    [
        # Formato das monocráticas, com a linha do DJe depois da do julgamento.
        (
            ("HC 113372 MC PROCESSO ELETRÔNICO\n      JULG-03/05/2012 UF-SP MIN-X\n      PROCESSO ELETRÔNICO\r\n"
            "      DJe-089 DIVULG 07/05/2012 PUBLIC 08/05/2012\nHC 91220\n      JULG-05/04/2013 UF-SP MIN-Y"),
            ["HC 113372 MC", "HC 91220"],
        ),
        # Formato dos acórdãos, com linha vazia entre as decisões e espaço sobrando.
        (
            ("ARE 1439105 AgR-segundo-ED PROCESSO ELETRÔNICO \r\n          JULG-05-02-2013  UF-BA  TURMA-01\r\n\r\n"
            "HC 112801  ACÓRDÃO ELETRÔNICO\r\n          JULG-05-02-2013  UF-RS"),
            ["ARE 1439105 AgR-segundo-ED", "HC 112801"],
        ),
    ],
    ids=["monocraticas", "acordaos"],
)
@pytest.mark.parametrize("coluna", [DECISAO, ACORDAO])
def test_formatos_da_lista(coluna, texto, processos):
    linha = _tabela("single_page", **{DECISAO: None, coluna: texto}).iloc[0]

    assert linha["processos_mesmo_sentido"] == processos
    assert linha["n_decisoes"] == 1 + len(processos)


def test_busca_vazia_tem_as_colunas():
    df = tabela_de_decisoes([])

    assert df.empty
    assert {"n_decisoes", "processos_mesmo_sentido"} <= set(df.columns)


def _raspador(mocker, resposta: Any) -> Any:
    stf = jus.scraper("stf", sleep_time=0)
    mocker.patch.object(stf, "_buscar", return_value=resposta)
    return stf


def _uma_pagina(nome: str) -> tuple[Any, int]:
    resposta = _resposta(nome)
    n = len(resposta["result"]["hits"]["hits"])
    resposta["result"]["hits"]["total"] = {"value": n, "relation": "eq"}
    return resposta, n


def test_listar_decisoes_avisa_com_o_numero_de_decisoes(mocker, tmp_path):
    resposta, n = _uma_pagina("results_normal_page_02")
    stf = _raspador(mocker, resposta)

    for opcoes in ({}, {"retomada": tmp_path / "stf"}, {"retomada": tmp_path / "stf"}):
        esperado = rf"1 de {n} linha\(s\) valem .* são {n + 1} decisões"
        with pytest.warns(LinhaComVariasDecisoesWarning, match=esperado):
            df = stf.listar_decisoes("x", base="decisoes", tamanho_pagina=n, **opcoes)
        assert df["n_decisoes"].sum() == n + 1
        assert ["Rcl 64425"] in list(df["processos_mesmo_sentido"])


def test_sem_lista_nao_avisa(mocker):
    resposta, n = _uma_pagina("results_normal_page_02")
    resposta = deepcopy(resposta)
    for hit in resposta["result"]["hits"]["hits"]:
        hit["_source"][DECISAO] = None
    stf = _raspador(mocker, resposta)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = stf.listar_decisoes("x", base="decisoes", tamanho_pagina=n)

    assert set(df["n_decisoes"]) == {1}


def test_pagina_gravada_por_versao_anterior_ganha_as_colunas():
    antiga = _tabela("results_normal_page_02").drop(columns=["n_decisoes", "processos_mesmo_sentido"])

    assert com_decisoes_da_linha(antiga)["n_decisoes"].sum() == len(antiga) + 1


def test_lista_em_formato_desconhecido_avisa():
    df = _tabela("single_page", **{DECISAO: "outro formato, sem processo"})

    with pytest.warns(UserWarning, match="não foi lida"):
        avisar_linhas_com_varias_decisoes(df)
