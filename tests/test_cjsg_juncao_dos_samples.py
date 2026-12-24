"""Guarda da junção dos ``cjsg`` (#12): as tabelas de todos os tribunais, lidas dos samples, se juntam.

Cada ``cjsg`` é lido dos próprios samples (``LEITURAS``, de ``tests/schemas/_output_columns.py``) e
devolvido pelo ``cjsg`` falso do raspador; ``jus.cjsg`` junta todos. Confere:

- todo raspador com ``cjsg`` tem leitura de samples e entra na junção;
- as colunas comuns (:data:`~juscraper.utils.varios_tribunais.COLUNAS_COMUNS`) abrem a tabela, cada uma no
  seu tipo em todo tribunal que a traz: o tribunal que passa a trazê-la entra na conferência sozinho;
- a coluna ``tribunal`` fica para a sigla: só os de :data:`TRAZ_COLUNA_TRIBUNAL` a trazem no próprio ``cjsg``;
- a coluna de mesmo nome em dois tribunais tem o mesmo tipo nos dois, fora de :data:`TIPOS_DIVERGENTES`.
  A coluna de um tribunal só fica de fora: o tipo dela não muda a junção.
"""
from __future__ import annotations

import datetime
import math
from collections import defaultdict
from numbers import Number

import pandas as pd

import juscraper as jus
from juscraper.core.tabelas import juntar_tabelas
from juscraper.utils.varios_tribunais import COLUNAS_COMUNS
from tests._helpers import classe_da_sigla
from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import LEITURAS, resultados_lidos
from tests.schemas._registro import INPUT_SCHEMAS

CJSG = sorted(sigla for sigla, endpoint in LEITURAS if endpoint == "cjsg")

TIPO_DAS_COMUNS: dict[str, type] = {
    "tribunal": str,
    "processo": str,
    "data_julgamento": datetime.date,
    "data_publicacao": datetime.date,
    "classe": str,
    "orgao_julgador": str,
    "relator": str,
    "ementa": str,
}

#: Coluna de mesmo nome que sai em tipos diferentes entre tribunais, com o motivo. A lista só diminui.
TIPOS_DIVERGENTES: dict[str, str] = {
    "id": "código interno de cada portal (texto no TJES, número no TJMT e no TJPA); não identifica a "
    "decisão entre tribunais",
}


#: Tribunal cujo ``cjsg`` já traz a coluna ``tribunal``, que ``jus.cjsg`` passa a ``nome_tribunal``, com o motivo.
#: A coluna é reservada à sigla: a lista só diminui.
TRAZ_COLUNA_TRIBUNAL: dict[str, str] = {
    "tjrs": "o nome por extenso que a API chama nome_tribunal; renomear no parser quebra a saída do TJRS.cjsg",
}


def _tabela_dos_samples(sigla: str) -> pd.DataFrame:
    return juntar_tabelas([pd.DataFrame(lido) for lido in resultados_lidos(sigla, "cjsg").values()], pd.DataFrame())


def _tipo(valor: object) -> str | None:
    """O tipo do valor para a junção; número inteiro e decimal contam juntos (o ``NaN`` faz o int virar float)."""
    if valor is None or valor is pd.NaT or (isinstance(valor, float) and math.isnan(valor)):
        return None
    if isinstance(valor, bool):
        return "bool"
    if isinstance(valor, Number):
        return "número"
    return type(valor).__name__


def test_todo_raspador_com_cjsg_tem_leitura_de_samples():
    assert sorted(sigla for sigla, endpoint in INPUT_SCHEMAS if endpoint == "cjsg") == CJSG


def test_samples_de_todos_os_cjsg_se_juntam(mocker):
    """Uma leitura dos samples para as três conferências: sem cache, o mutmut liga o parser a este teste."""
    tabelas = {sigla: _tabela_dos_samples(sigla) for sigla in CJSG}
    for sigla, tabela in tabelas.items():
        mocker.patch.object(classe_da_sigla(sigla), "cjsg", return_value=tabela)

    junta = jus.cjsg(CJSG, "dano moral")

    assert list(junta.columns[: len(COLUNAS_COMUNS)]) == list(COLUNAS_COMUNS)
    assert junta["tribunal"].value_counts().to_dict() == {sigla.upper(): len(t) for sigla, t in tabelas.items()}
    fora_do_tipo = {
        f"{tribunal}.{coluna}: {type(valor).__name__}"
        for coluna, tipo in TIPO_DAS_COMUNS.items()
        for tribunal, valor in zip(junta["tribunal"], junta[coluna], strict=True)
        if _tipo(valor) is not None and type(valor) is not tipo
    }
    assert sorted(fora_do_tipo) == []

    com_tribunal = sorted(sigla for sigla, tabela in tabelas.items() if "tribunal" in tabela.columns)
    exigir_sem_sobra("TRAZ_COLUNA_TRIBUNAL", TRAZ_COLUNA_TRIBUNAL, com_tribunal)
    assert [sigla for sigla in com_tribunal if sigla not in TRAZ_COLUNA_TRIBUNAL] == []

    tipos_por_tribunal: dict[str, dict[str, set[str]]] = defaultdict(dict)
    for sigla, tabela in tabelas.items():
        for coluna, valores in tabela.items():
            if tipos := {tipo for valor in valores if (tipo := _tipo(valor)) is not None}:
                tipos_por_tribunal[str(coluna)][sigla] = tipos
    divergentes = {
        coluna: {sigla: sorted(tipos) for sigla, tipos in por_tribunal.items()}
        for coluna, por_tribunal in tipos_por_tribunal.items()
        if len(por_tribunal) > 1 and len(set().union(*por_tribunal.values())) > 1
    }
    exigir_sem_sobra("TIPOS_DIVERGENTES", TIPOS_DIVERGENTES, divergentes)
    assert {coluna: tipos for coluna, tipos in divergentes.items() if coluna not in TIPOS_DIVERGENTES} == {}


def test_toda_coluna_comum_tem_tipo():
    assert list(TIPO_DAS_COMUNS) == list(COLUNAS_COMUNS)
