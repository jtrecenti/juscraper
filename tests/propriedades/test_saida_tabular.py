"""Propriedades da saída tabular: o texto ausente sai ``None`` em toda versão do pandas."""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from juscraper.core.base import _texto_ausente_como_none

_AUSENTES = st.sampled_from([None, np.nan, pd.NA, pd.NaT])
_TEXTOS = st.lists(st.one_of(st.text(max_size=5), _AUSENTES), min_size=1, max_size=8)
_DATAS = st.lists(st.one_of(st.dates(), st.just(pd.NaT)), min_size=1, max_size=8)


def _ausente(valor: object) -> bool:
    return valor is None or valor is pd.NA or valor is pd.NaT or (isinstance(valor, float) and np.isnan(valor))


@given(_TEXTOS)
def test_texto_ausente_sai_none_e_o_resto_fica(valores: list[Any]) -> None:
    """Na coluna de texto, todo ausente (``NaN``, ``NaT``, ``pd.NA``) vira ``None``; o texto fica como veio.

    Corrigido em 724f79e0: no pandas 2 a coluna ``object`` trazia ``NaN`` na
    chave que faltava num registro, e a mesma chamada devolvia ``NaN`` em 3.14
    e ``None`` em 3.15. A tabela recebida não pode mudar.
    """
    tabela = pd.DataFrame({"ementa": pd.Series(valores, dtype=object)})
    recebida = tabela.copy()
    saida = _texto_ausente_como_none(tabela)
    pd.testing.assert_frame_equal(tabela, recebida)
    assert list(saida["ementa"]) == [None if _ausente(valor) else valor for valor in valores]
    assert _texto_ausente_como_none(saida) is saida


@given(_DATAS)
def test_coluna_de_datas_em_object_mantem_o_nat(valores: list[date | Any]) -> None:
    """A coluna ``object`` de ``date`` (o ``.dt.date`` dos parsers) mantém o ``NaT``, ausente do próprio tipo.

    Corrigido em 4f1cec5b: ela era tratada como texto, o ``NaT`` virava
    ``None`` e ``coluna.apply(lambda d: d.year)`` passava a levantar.
    """
    tem_data = any(valor is not pd.NaT for valor in valores)  # ``NaT`` também é instância de ``date``
    tabela = pd.DataFrame({"data_julgamento": pd.Series(valores, dtype=object)})
    saida = _texto_ausente_como_none(tabela)
    if tem_data:
        assert saida is tabela
    else:  # Só ausentes: não há tipo a preservar, e a coluna vira ``None``.
        assert list(saida["data_julgamento"]) == [None] * len(valores)
