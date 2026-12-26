"""Testes de integracao (live) das arvores de selecao eSAJ.

Batem nos endpoints reais ``*TreeSelect.do``. Excluidos por padrao; rode com
``pytest -m integration -k arvore``. Usam so as arvores menores (classes do
TJSP e de um eSAJ-puro) para nao baixar os 3-5 MB de assuntos/varas. Refs #228.
"""
import pytest

import juscraper as jus
from juscraper.courts._esaj.classes import CLASSES_DO_CJSG
from tests.tjsp._arvore_integration import ARVORE_COLUNAS


@pytest.mark.integration
def test_tjsp_listar_classes_live():
    df = jus.scraper("tjsp").listar_classes()
    assert set(df.columns) == ARVORE_COLUNAS
    assert len(df) > 50
    assert df["selecionavel"].sum() > 0
    # Raiz acentuada confirma a decodificacao UTF-8 ponta a ponta.
    raizes = set(df.loc[df["id_pai"].isna(), "nome"])
    assert any("Í" in nome or "Ã" in nome for nome in raizes)
    # A lista fixa que separa ``classe`` e ``assunto`` no cjsg (#1466): a classe nova entra nela.
    assert set(df.loc[df["selecionavel"], "nome"]) <= CLASSES_DO_CJSG


@pytest.mark.integration
def test_tjsp_listar_classes_primeiro_grau_live():
    df = jus.scraper("tjsp").listar_classes(grau="1")
    assert set(df.columns) == ARVORE_COLUNAS
    assert len(df) > 50


@pytest.mark.integration
def test_esaj_puro_listar_classes_live():
    # Qualquer eSAJ-puro serve. O TJAL responde ao runner do GitHub, enquanto o
    # TJAM recusa a conexão e está fora da execução completa do CI.
    df = jus.scraper("tjal").listar_classes()
    assert set(df.columns) == ARVORE_COLUNAS
    assert len(df) > 10
    assert set(df.loc[df["selecionavel"], "nome"]) <= CLASSES_DO_CJSG
