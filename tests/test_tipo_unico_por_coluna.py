"""Guarda do tipo único por coluna (#12): cada coluna da tabela sai num tipo só, lida dos samples.

Cada endpoint de ``LEITURAS`` (``tests/schemas/_output_columns.py``) é lido de todos os samples dele, e cada coluna
de primeiro nível (também as das tabelas de um dict, como ``basicos.processo`` no ``cpopg`` do eSAJ) traz um tipo
só, pelo :func:`~tests.schemas._output_columns.tipo_da_celula`: a célula vazia não conta, e inteiro e decimal contam
juntos. A coluna que mistura ``198`` e ``"198"`` (o ``codigoClasseCnj`` do TJDFT) perdia em silêncio, em
``df[df.codigoClasseCnj == 198]``, as linhas em texto. A exceção fica em :data:`TIPOS_MISTURADOS`, com o motivo.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest

from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import CASOS, resultados_lidos, tipo_da_celula

#: ``(tribunal, endpoint, coluna)`` que sai em mais de um tipo, com o motivo. A lista só diminui.
TIPOS_MISTURADOS: dict[tuple[str, str, str], str] = {
    ("falcao", "listar_decisoes", "referenciaLegislativa"): "campo bruto que cada coleção define: lista de "
    "etiquetas (art_186_ccb) nas de decisões, texto livre em precedentes; cada chamada lê uma coleção só",
}


def _colunas(resultado: Any, prefixo: str = "") -> Iterator[tuple[str, list]]:
    """``(coluna, valores)`` de cada coluna do resultado: DataFrame, lista de linhas ou dict de tabelas."""
    if isinstance(resultado, list):
        resultado = pd.DataFrame(resultado)
    if isinstance(resultado, pd.DataFrame):
        for nome, valores in resultado.items():
            yield f"{prefixo}{nome}", valores.tolist()
        return
    assert isinstance(resultado, dict), f"resultado de LEITURAS fora do formato: {type(resultado).__name__}"
    for nome, tabela in resultado.items():
        yield from _colunas(tabela, f"{prefixo}{nome}.")


def _misturadas(tribunal: str, endpoint: str) -> dict[str, dict[str, int]]:
    """Coluna -> quantas células de cada tipo, só nas colunas com mais de um tipo nos samples do endpoint."""
    tipos: dict[str, Counter[str]] = defaultdict(Counter)
    for resultado in resultados_lidos(tribunal, endpoint).values():
        for coluna, valores in _colunas(resultado):
            tipos[coluna].update(tipo for valor in valores if (tipo := tipo_da_celula(valor)) is not None)
    return {coluna: dict(contagem) for coluna, contagem in tipos.items() if len(contagem) > 1}


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_coluna_sai_num_tipo_so(tribunal, endpoint):
    misturadas = {
        coluna: tipos
        for coluna, tipos in _misturadas(tribunal, endpoint).items()
        if (tribunal, endpoint, coluna) not in TIPOS_MISTURADOS
    }
    assert misturadas == {}, (
        f"{tribunal}.{endpoint}: coluna com mais de um tipo nos samples (tipo: células). Converta no parser para um "
        "tipo só (o código em texto, '198', em int) ou ponha a coluna em TIPOS_MISTURADOS com o motivo."
    )


def test_tipos_misturados_ainda_casam_com_os_samples():
    """A coluna de :data:`TIPOS_MISTURADOS` cujos samples já saem num tipo só sai da lista."""
    endpoints = {(tribunal, endpoint) for tribunal, endpoint, _ in TIPOS_MISTURADOS}
    achadas = {
        (tribunal, endpoint, coluna) for tribunal, endpoint in endpoints for coluna in _misturadas(tribunal, endpoint)
    }
    exigir_sem_sobra("TIPOS_MISTURADOS", TIPOS_MISTURADOS, achadas)
