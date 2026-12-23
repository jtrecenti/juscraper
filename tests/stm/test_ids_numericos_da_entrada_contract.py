"""O id numérico na entrada dos lotes do STM: sai na linha ``entrada_invalida`` como veio, sem pedido.

O escalar do numpy (a célula de uma coluna de números) vira o número do
Python; só a célula vazia vira ``None``.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pytest
import responses

import juscraper as jus

pytestmark = pytest.mark.usefixtures("pausas")


@responses.activate
def test_id_numerico_do_numpy_sai_com_o_numero_na_linha_recusada():
    stm = jus.scraper("stm", sleep_time=0)
    ids: list[Any] = [np.int64(123), np.int64(7)]  # a assinatura anota str; a célula da coluna de números chega assim

    with pytest.warns(UserWarning, match="processo 123: entrada_invalida; processo 7: entrada_invalida"):
        df = stm.movimentacoes(ids)

    assert len(responses.calls) == 0
    assert df[["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": 123, "motivo_falha": "entrada_invalida"},
        {"id_processo": 7, "motivo_falha": "entrada_invalida"},
    ]


@responses.activate
def test_id_do_numpy_junto_de_um_texto_sai_como_int_do_python():
    """Com um texto na mesma entrada, a coluna fica ``object`` com o tipo de cada id: ``int``, não ``np.int64``."""
    ids: list[Any] = [np.int64(123), "x y"]

    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = jus.scraper("stm", sleep_time=0).movimentacoes(ids)

    assert len(responses.calls) == 0
    assert [(type(v), v) for v in df["id_processo"]] == [(int, 123), (str, "x y")]
