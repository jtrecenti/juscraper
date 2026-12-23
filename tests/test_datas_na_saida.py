"""A coluna de data sai em ``datetime.date``, nunca em texto (ver "Datas na saída" do CONTRIBUTING).

Em texto, a data ordena pelo dia, o recorte por período devolve linhas erradas e
a junção com outros tribunais falha sem erro (#12, #1272).

- :func:`test_nenhuma_coluna_de_data_em_texto`: guarda. O parser de todo endpoint
  de :data:`tests.schemas._output_columns.LEITURAS` roda sobre todos os samples, e
  nenhuma célula de coluna de data (``data``, ``data_*``, ``dt_*``, também nas
  tabelas aninhadas, como ``movimentacoes[].data``) é texto. Os campos brutos que
  a API repassa com o nome dela (``dataJulgamento``, ``_raw``) ficam de fora.
- :data:`DATAS_EM_TEXTO`: a coluna que fica em texto, com o motivo. A lista só
  diminui: a entrada cujos samples já não trazem texto reprova.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest

from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import CASOS, LEITURAS, resultados_lidos

#: O nome da coluna de data que o juscraper dá; o nome da API (``dataJulgamento``) não casa.
COLUNA_DE_DATA = re.compile(r"(data|dt)(_[a-z0-9_]+)?")

_DATA_E_HORA = "data com hora real, em texto até a decisão sobre data e hora ('Datas na saída' do CONTRIBUTING)"

#: ``(tribunal, endpoint, coluna)`` que fica em texto, com o motivo.
DATAS_EM_TEXTO: dict[tuple[str, str, str], str] = {
    **{
        (sigla, "cpopg", "basicos.data_distribuicao"): f"'dd/mm/aaaa às hh:mm - Livre', {_DATA_E_HORA}"
        for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")
        if (sigla, "cpopg") in LEITURAS
    },
    **{
        (sigla, endpoint, coluna): _DATA_E_HORA
        for sigla, endpoint in (("trf1", "cpopg"), ("trf1", "cposg"), ("trf3", "cpopg"), ("trf3", "cposg"))
        for coluna in ("movimentacoes[].data", "documentos[].data")
    },
    ("trf5", "cpopg", "movimentacoes[].data"): _DATA_E_HORA,
    ("tjpe", "cpopg", "movimentacoes[].data"): _DATA_E_HORA,
    ("trf6", "cpopg", "data_autuacao"): _DATA_E_HORA,
    ("trf6", "cpopg", "movimentacoes[].data_hora"): _DATA_E_HORA,
    **{
        ("pdpj", endpoint, coluna): f"ISO com hora e sem fuso, {_DATA_E_HORA}"
        for endpoint, coluna in (
            ("cpopg", "data_atualizacao"),
            ("documentos", "data_juntada"),
            ("movimentos", "data_hora"),
            ("pesquisa", "data_atualizacao"),
            ("pesquisa", "data_primeiro_ajuizamento"),
            ("pesquisa", "data_ultimo_movimento"),
        )
    },
    # Medido nos samples de 23/12/2026: 18 de 174 datas são intervalos.
    ("stm", "listar_processos", "data_crime"): "texto livre do portal, com intervalo ('08/01/2010 a 08/01/2010')",
}


def _celulas(resultado: Any, caminho: str = "") -> Iterator[tuple[str, Any]]:
    """``(coluna, valor)`` de cada célula, com o caminho das tabelas aninhadas (``movimentacoes[].data``)."""
    if isinstance(resultado, pd.DataFrame):
        for nome in resultado.columns:
            for valor in resultado[nome].tolist():
                yield from _celulas(valor, f"{caminho}.{nome}".lstrip("."))
    elif isinstance(resultado, dict):
        for chave, valor in resultado.items():
            yield from _celulas(valor, f"{caminho}.{chave}".lstrip("."))
    elif isinstance(resultado, (list, tuple)):
        for item in resultado:
            yield from _celulas(item, f"{caminho}[]")
    else:
        yield caminho, resultado


def _datas_em_texto(tribunal: str, endpoint: str) -> Iterator[tuple[str, str, str]]:
    """``(arquivo, coluna, valor)`` de cada célula de coluna de data em texto nos samples do endpoint."""
    for arquivo, resultado in resultados_lidos(tribunal, endpoint).items():
        tabela = pd.DataFrame(resultado) if isinstance(resultado, list) else resultado
        for coluna, valor in _celulas(tabela):
            folha = coluna.rsplit(".", 1)[-1].removesuffix("[]")
            if isinstance(valor, str) and valor.strip() and COLUNA_DE_DATA.fullmatch(folha):
                yield arquivo, coluna, valor


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_nenhuma_coluna_de_data_em_texto(tribunal, endpoint):
    achados = sorted(
        f"{coluna} = {valor!r} ({arquivo})"
        for arquivo, coluna, valor in _datas_em_texto(tribunal, endpoint)
        if (tribunal, endpoint, coluna) not in DATAS_EM_TEXTO
    )
    assert not achados, (
        f"{tribunal}.{endpoint} entrega coluna de data em texto. Converta no parser com o conversor do formato "
        f"(coerce_br_date_columns, coerce_iso_date_columns; ver 'Datas na saída' do CONTRIBUTING) ou ponha a "
        f"coluna em DATAS_EM_TEXTO com o motivo: {achados[:5]}"
    )


def test_datas_em_texto_ainda_casam_com_os_samples():
    """A coluna de :data:`DATAS_EM_TEXTO` cujos samples já não trazem texto sai da lista."""
    endpoints = {(tribunal, endpoint) for tribunal, endpoint, _ in DATAS_EM_TEXTO}
    em_texto = {
        (tribunal, endpoint, coluna)
        for tribunal, endpoint in endpoints & set(LEITURAS)
        for _, coluna, _ in _datas_em_texto(tribunal, endpoint)
    }
    exigir_sem_sobra("DATAS_EM_TEXTO", DATAS_EM_TEXTO, em_texto)
