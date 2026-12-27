"""Guarda da junção dos ``cjsg`` (#12) e dos ``cjpg`` (#1373): as tabelas dos samples de todos os tribunais se juntam.

Cada ``cjsg`` e cada ``cjpg`` é lido dos próprios samples (``LEITURAS``, de ``tests/schemas/_output_columns.py``)
e devolvido pelo método falso do raspador; ``jus.cjsg`` e ``jus.cjpg`` juntam todos. Confere, por método:

- todo raspador com o método tem leitura de samples, entra na junção e declara o schema de entrada dele
  (``INPUT_CJSG``, ``INPUT_CJPG``), pelo qual ``jus.cjsg`` e ``jus.cjpg`` conferem a chamada;
- as colunas comuns (:data:`~juscraper.utils.varios_tribunais.COLUNAS_COMUNS`) abrem a tabela, cada uma no
  seu tipo em todo tribunal que a traz: o tribunal que passa a trazê-la entra na conferência sozinho;
- nenhuma tabela traz as colunas de :data:`COLUNAS_RESERVADAS`: ``tribunal`` fica para a sigla (o nome por
  extenso do TJRS sai em ``nome_tribunal``), e no ``cjpg`` o texto da sentença sai em ``inteiro_teor``;
- a coluna de mesmo nome em dois tribunais tem o mesmo tipo nos dois, fora de :data:`TIPOS_DIVERGENTES`.
  A coluna de um tribunal só fica de fora: o tipo dela não muda a junção, e o tipo único dentro do tribunal fica
  em ``test_tipo_unico_por_coluna.py``.
"""
from __future__ import annotations

import datetime
from collections import defaultdict

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.tabelas import juntar_tabelas
from juscraper.schemas import OutputCJPGBase, OutputCJSGBase
from juscraper.utils.varios_tribunais import COLUNAS_COMUNS, Metodo
from tests._helpers import classe_da_sigla
from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import LEITURAS, resultados_lidos, tipo_da_celula
from tests.schemas._registro import INPUT_SCHEMAS, resolve

METODOS: tuple[Metodo, ...] = ("cjsg", "cjpg")

TIPO_DAS_COMUNS: dict[Metodo, dict[str, type]] = {
    "cjsg": {
        "tribunal": str,
        "processo": str,
        "data_julgamento": datetime.date,
        "data_publicacao": datetime.date,
        "classe": str,
        "assunto": str,
        "orgao_julgador": str,
        "instancia": str,
        "tipo_decisao": str,
        "relator": str,
        "ementa": str,
    },
    "cjpg": {
        "tribunal": str,
        "processo": str,
        "data_julgamento": datetime.date,
        "classe": str,
        "assunto": str,
        "orgao_julgador": str,
        "relator": str,
        "comarca": str,
        "inteiro_teor": str,
    },
}

#: Colunas que nenhuma tabela do método traz, com o motivo.
COLUNAS_RESERVADAS: dict[Metodo, dict[str, str]] = {
    "cjsg": {"tribunal": "a sigla, que jus.cjsg põe"},
    "cjpg": {
        "tribunal": "a sigla, que jus.cjpg põe",
        "decisao": "o texto da sentença sai em inteiro_teor, como nos demais cjpg (#1373)",
    },
}

#: Coluna de mesmo nome que sai em tipos diferentes entre tribunais, com o motivo. A lista só diminui.
TIPOS_DIVERGENTES: dict[Metodo, dict[str, str]] = {
    "cjsg": {
        "id": "código interno de cada portal (texto no TJES, número no TJMT e no TJPA); não identifica a "
        "decisão entre tribunais",
    },
    "cjpg": {},
}


def _siglas(metodo: Metodo) -> list[str]:
    return sorted(sigla for sigla, endpoint in LEITURAS if endpoint == metodo)


def _tabela_dos_samples(sigla: str, metodo: Metodo) -> pd.DataFrame:
    return juntar_tabelas([pd.DataFrame(lido) for lido in resultados_lidos(sigla, metodo).values()], pd.DataFrame())


@pytest.mark.parametrize("metodo", METODOS)
def test_todo_raspador_com_o_metodo_tem_leitura_de_samples_e_schema(metodo):
    registrados = {sigla: resolve(*schema) for (sigla, endpoint), schema in INPUT_SCHEMAS.items() if endpoint == metodo}
    assert sorted(registrados) == _siglas(metodo)
    declarados = {sigla: getattr(classe_da_sigla(sigla), f"INPUT_{metodo.upper()}", None) for sigla in registrados}
    assert declarados == registrados


@pytest.mark.parametrize("metodo", METODOS)
def test_samples_de_todos_os_tribunais_se_juntam(mocker, metodo):
    """Uma leitura dos samples para as três conferências: na mutação, que lê sem cache, cada leitura a mais custa."""
    siglas = _siglas(metodo)
    tabelas = {sigla: _tabela_dos_samples(sigla, metodo) for sigla in siglas}
    for sigla, tabela in tabelas.items():
        mocker.patch.object(classe_da_sigla(sigla), metodo, return_value=tabela)

    junta = getattr(jus, metodo)(siglas, "dano moral")

    comuns = COLUNAS_COMUNS[metodo]
    assert list(junta.columns[: len(comuns)]) == list(comuns)
    assert junta["tribunal"].value_counts().to_dict() == {sigla.upper(): len(t) for sigla, t in tabelas.items()}
    fora_do_tipo = {
        f"{tribunal}.{coluna}: {type(valor).__name__}"
        for coluna, tipo in TIPO_DAS_COMUNS[metodo].items()
        for tribunal, valor in zip(junta["tribunal"], junta[coluna], strict=True)
        if tipo_da_celula(valor) is not None and type(valor) is not tipo
    }
    assert sorted(fora_do_tipo) == []

    reservadas = {
        sigla: sorted(set(COLUNAS_RESERVADAS[metodo]) & set(tabela.columns)) for sigla, tabela in tabelas.items()
    }
    assert {sigla: colunas for sigla, colunas in reservadas.items() if colunas} == {}

    tipos_por_tribunal: dict[str, dict[str, set[str]]] = defaultdict(dict)
    for sigla, tabela in tabelas.items():
        for coluna, valores in tabela.items():
            if tipos := {tipo for valor in valores if (tipo := tipo_da_celula(valor)) is not None}:
                tipos_por_tribunal[str(coluna)][sigla] = tipos
    divergentes = {
        coluna: {sigla: sorted(tipos) for sigla, tipos in por_tribunal.items()}
        for coluna, por_tribunal in tipos_por_tribunal.items()
        if len(por_tribunal) > 1 and len(set().union(*por_tribunal.values())) > 1
    }
    exigir_sem_sobra("TIPOS_DIVERGENTES", TIPOS_DIVERGENTES[metodo], divergentes)
    assert {coluna: tipos for coluna, tipos in divergentes.items() if coluna not in TIPOS_DIVERGENTES[metodo]} == {}


@pytest.mark.parametrize(("metodo", "base"), [("cjsg", OutputCJSGBase), ("cjpg", OutputCJPGBase)])
def test_colunas_da_base_estao_entre_as_comuns(metodo, base):
    """O schema base de saída do método não declara coluna que ``jus.cjsg``/``jus.cjpg`` não ponham na frente."""
    assert set(base.model_fields) <= set(COLUNAS_COMUNS[metodo])


@pytest.mark.parametrize("metodo", METODOS)
def test_toda_coluna_comum_tem_tipo(metodo):
    assert list(TIPO_DAS_COMUNS[metodo]) == list(COLUNAS_COMUNS[metodo])
