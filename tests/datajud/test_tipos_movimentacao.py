"""Categorias de ``tipos_movimentacao``, conferidas com a tabela de movimentos do CNJ (#1450)."""
from __future__ import annotations

import itertools

import pytest

from juscraper.aggregators.datajud.movimentos import (
    JULGAMENTOS_QUE_NAO_SAO_SENTENCA,
    MOVIMENTOS_DE_DECISAO,
    MOVIMENTOS_DE_JULGAMENTO,
    TIPOS_MOVIMENTACAO,
)

#: (parte, todo): os únicos pares de categorias que podem ter código em comum.
CONTIDAS = {("sentenca", "julgamento"), ("tutela", "decisao")}


@pytest.mark.parametrize(("uma", "outra"), list(itertools.combinations(TIPOS_MOVIMENTACAO, 2)))
def test_codigo_nao_se_repete_em_categorias_incompativeis(uma, outra):
    """Um código em duas categorias só quando uma é parte da outra, e aí a parte cabe inteira."""
    codigos_uma, codigos_outra = set(TIPOS_MOVIMENTACAO[uma]), set(TIPOS_MOVIMENTACAO[outra])
    if (uma, outra) in CONTIDAS:
        assert codigos_uma < codigos_outra
    elif (outra, uma) in CONTIDAS:
        assert codigos_outra < codigos_uma
    else:
        assert not codigos_uma & codigos_outra


@pytest.mark.parametrize("categoria", TIPOS_MOVIMENTACAO)
def test_categoria_sem_codigo_repetido(categoria):
    codigos = TIPOS_MOVIMENTACAO[categoria]
    assert codigos
    assert len(codigos) == len(set(codigos))


@pytest.mark.parametrize(
    ("ramo", "raiz"), [(MOVIMENTOS_DE_DECISAO, 3), (MOVIMENTOS_DE_JULGAMENTO, 193)], ids=["decisao", "julgamento"]
)
def test_todo_movimento_sobe_ate_a_raiz_do_ramo(ramo, raiz):
    """O pai de cada código está na tabela, até a raiz, filha do ramo 1 (Magistrado): baixa e trânsito não entram."""
    for codigo in ramo:
        atual, passos = codigo, 0
        while atual != raiz:
            atual, passos = ramo[atual][0], passos + 1
            assert passos <= len(ramo), f"{codigo}: ciclo na tabela"
    assert ramo[raiz][0] == 1


@pytest.mark.parametrize(
    ("categoria", "entram", "nao_entram"),
    [
        pytest.param("decisao", {3, 12164, 332}, {442, 11009, 11010}, id="decisao-sem-despacho"),
        pytest.param(
            "sentenca", {219, 220, 221, 454, 463, 466}, {237, 240, 247, 198}, id="sentenca-sem-recurso-com-extincao"
        ),
        pytest.param("julgamento", {219, 237, 239, 442}, {22, 848}, id="julgamento-sem-baixa"),
        pytest.param("tutela", {332, 785, 339, 792}, {12258, 12259}, id="tutela-com-liminar"),
        pytest.param("transito_julgado", {848}, {871, 13016}, id="transito"),
    ],
)
def test_codigos_conferidos_na_tabela_do_cnj(categoria, entram, nao_entram):
    codigos = set(TIPOS_MOVIMENTACAO[categoria])
    assert entram <= codigos
    assert not nao_entram & codigos


def test_o_que_nao_e_sentenca_esta_no_ramo_do_julgamento():
    assert MOVIMENTOS_DE_JULGAMENTO.keys() > JULGAMENTOS_QUE_NAO_SAO_SENTENCA
