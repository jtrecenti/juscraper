"""A data que o backend grava no lugar da que falta sai vazia, igual à célula que veio sem data.

Vários backends gravam um "zero" de data em vez de deixá-la vazia: 01/01/1970
(época Unix), 30/12/1899 (Delphi e OLE), 01/01/1900 (SQL Server) e
01/01/0001 (.NET). Quem analisa os dados tomaria esse valor por uma data
real.

- :data:`CASOS`: cada tribunal com o marcador medido tem um sample real
  dele, e o parser o entrega vazio. Antes da regra, as colunas traziam o
  marcador (``"30/12/1899"``, ``date(1, 1, 1)``) e o teste reprovava.
- :func:`test_nenhum_sample_entrega_data_marcador`: guarda. O parser de todo
  endpoint de :data:`tests.schemas._output_columns.LEITURAS` roda sobre
  todos os samples, e nenhuma célula, em qualquer coluna, é uma das datas de
  :data:`MARCADORES`. Sample novo com o marcador num tribunal sem a regra
  reprova: medir ao vivo e aplicar ``esvaziar_data_ausente`` no parser, ou,
  se a data for real (acervo histórico), pôr a coluna em :data:`DATAS_REAIS`
  com o motivo.

O marcador só vale com evidência de sondagem ao vivo pelo filtro de data no dia dele (muitos registros no mesmo
dia, data anterior ao tribunal ou ao sistema, processos numerados anos depois da data); data antiga plausível fica
como veio. O parser chama ``esvaziar_data_ausente(df, colunas, DATA_AUSENTE)`` antes de converter as colunas, e
``DATA_AUSENTE`` traz a medição num comentário (quantas decisões, de que período e em que data).
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pandas as pd
import pytest

from juscraper.core.parse_utils import ler_data_br
from juscraper.courts.tjrn.parse import cjsg_parse_manager as cjsg_tjrn
from tests._helpers import load_sample
from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import CASOS as LEITURAS_DE_SAMPLES
from tests.schemas._output_columns import LEITURAS, _pasta, resultados_lidos

#: Os "zeros" de data conhecidos. 31/12/1969 é a época Unix lida no fuso de Brasília.
MARCADORES = frozenset({date(1970, 1, 1), date(1969, 12, 31), date(1899, 12, 30), date(1900, 1, 1), date(1, 1, 1)})

#: ``(tribunal, endpoint, coluna)`` em que uma data de :data:`MARCADORES` é real, com o motivo.
DATAS_REAIS: dict[tuple[str, str, str], str] = {}

_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[T ][\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?", re.ASCII)


def _data(valor: Any) -> date | None:
    """A data da célula: ``date``, ``datetime`` ou o texto que é só uma data (ISO ou ``DD/MM/AAAA``)."""
    if isinstance(valor, datetime):
        return None if pd.isna(valor) else valor.date()
    if isinstance(valor, date):
        return valor
    texto = valor.strip() if isinstance(valor, str) else ""
    if not (10 <= len(texto) <= 35) or not texto[0].isdigit():
        return None
    if achado := _ISO.fullmatch(texto):
        try:
            return date(*map(int, achado.groups()))
        except ValueError:
            return None
    return ler_data_br(texto, com_hora=True)


def _celulas(resultado: Any, coluna: str = "") -> Iterator[tuple[str, Any]]:
    """``(coluna, valor)`` de cada célula, também dentro de listas e dicionários."""
    if isinstance(resultado, pd.DataFrame):
        for nome in resultado.columns:
            serie = resultado[nome]
            if pd.api.types.is_numeric_dtype(serie.dtype) or pd.api.types.is_bool_dtype(serie.dtype):
                continue
            nome_str = str(nome)
            for valor in serie.tolist():
                if isinstance(valor, (dict, list, tuple)):
                    yield from _celulas(valor, nome_str)
                else:
                    yield nome_str, valor
    elif isinstance(resultado, dict):
        for chave, valor in resultado.items():
            yield from _celulas(valor, f"{coluna}.{chave}".strip("."))
    elif isinstance(resultado, (list, tuple)):
        for item in resultado:
            yield from _celulas(item, coluna)
    else:
        yield coluna, resultado


def _marcadores(tribunal: str, endpoint: str) -> Iterator[tuple[str, str, Any]]:
    """``(arquivo, coluna de topo, valor)`` de cada célula com data de :data:`MARCADORES` nos samples do endpoint."""
    for arquivo, resultado in resultados_lidos(tribunal, endpoint).items():
        for coluna, valor in _celulas(resultado):
            if _data(valor) in MARCADORES:
                yield arquivo, coluna.split(".")[0], valor


@pytest.mark.parametrize(("tribunal", "endpoint"), LEITURAS_DE_SAMPLES)
def test_nenhum_sample_entrega_data_marcador(tribunal, endpoint):
    achados = sorted(
        f"{arquivo}: {coluna} = {valor!r}"
        for arquivo, coluna, valor in _marcadores(tribunal, endpoint)
        if (tribunal, endpoint, coluna) not in DATAS_REAIS
    )
    assert not achados, (
        f"{tribunal}.{endpoint} entrega data-marcador, que o backend grava no lugar da que falta "
        f"(medir ao vivo e aplicar esvaziar_data_ausente com DATA_AUSENTE no parser, ou pôr a coluna em DATAS_REAIS "
        f"com o motivo): {achados[:5]}"
    )


def test_datas_reais_ainda_casam_com_os_samples():
    """A coluna de :data:`DATAS_REAIS` cujos samples já não trazem data de :data:`MARCADORES` sai da lista."""
    endpoints = {(tribunal, endpoint) for tribunal, endpoint, _ in DATAS_REAIS} & set(LEITURAS)
    com_marcador = {
        (tribunal, endpoint, coluna)
        for tribunal, endpoint in endpoints
        for _, coluna, _ in _marcadores(tribunal, endpoint)
    }
    exigir_sem_sobra("DATAS_REAIS", DATAS_REAIS, com_marcador)


# ------------------------------------------------------------------ contratos


@dataclass(frozen=True)
class Caso:
    tribunal: str
    endpoint: str
    arquivo: str
    marcador: str
    """O marcador como vem no sample, para provar que o sample o traz."""
    colunas: tuple[str, ...]
    vazias: int | None = None
    """Linhas vazias esperadas em cada coluna; ``None``: todas."""
    tabela: str | None = None
    """A tabela do resultado com várias (``cpopg`` do eSAJ); ``None``: o resultado é a tabela."""


CASOS = [
    # Uma decisão de 6, julgada "em 30/12/1899" e publicada em 2013.
    Caso("tjms", "cjsg", "monocratica_single_page.html", "30/12/1899", ("data_julgamento",), vazias=1),
    Caso("tjsp", "cjpg", "disponibilizacao_1899.html", "30/12/1899", ("data_disponibilizacao",)),
    Caso("tjrn", "cjsg", "dia_1899_sem_data.json", '"1899-12-30"', ("data_julgamento", "data_publicacao")),
    Caso("tjsc", "cjsg", "dia_1900_sem_julgamento.html", "01/01/1900", ("data_julgamento",)),
    Caso("tjmt", "cjsg", "monocraticas_publicacao_0001.json", '"0001-01-01T00:00:00"', ("data_publicacao",)),
    Caso("tjpa", "cjsg", "dia_1970_julgamento_texto.json", '"1970-01-01"', ("data_julgamento",)),
    # A última de quatro movimentações, o trânsito em julgado de uma ação penal de 2011.
    Caso("tjsp", "cpopg", "movimentacao_1899.html", "30/12/1899", ("data",), vazias=1, tabela="movimentacoes"),
]


@pytest.mark.parametrize("caso", CASOS, ids=[f"{c.tribunal}-{c.endpoint}-{c.arquivo}" for c in CASOS])
def test_data_marcador_sai_vazia(caso):
    caminho = _pasta(caso.tribunal, caso.endpoint, LEITURAS[(caso.tribunal, caso.endpoint)]) / caso.arquivo
    assert caso.marcador in caminho.read_bytes().decode("utf-8", "replace")

    resultado = resultados_lidos(caso.tribunal, caso.endpoint)[caso.arquivo]
    tabela = resultado[caso.tabela] if caso.tabela else resultado

    assert len(tabela)
    for coluna in caso.colunas:
        vazias = int(tabela[coluna].isna().sum())
        assert vazias == (len(tabela) if caso.vazias is None else caso.vazias), coluna


def test_tjrn_cai_na_assinatura_da_ementa_quando_a_do_teor_e_o_marcador():
    """``data_julgamento`` é a assinatura do teor ou, sem ela, a da ementa: o marcador no teor não esconde a ementa."""
    resposta = json.loads(load_sample("tjrn", "cjsg/dia_1899_sem_data.json"))
    fonte = resposta["hits"]["hits"][0]["_source"]
    assert fonte["dt_assinatura_teor"] == "1899-12-30"
    fonte["dt_assinatura_ementa"] = "2015-03-02"

    tabela = cjsg_tjrn([resposta])

    assert tabela["data_julgamento"].iloc[0] == date(2015, 3, 2)
    assert tabela["data_julgamento"].iloc[1:].isna().all()
