"""Ida e volta da tabela de uma unidade em JSON com gzip (``utils/pagination/_tabelas.py``)."""
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd

from juscraper.utils.pagination import _tabelas


def _ida_e_volta(*tabelas: pd.DataFrame) -> pd.DataFrame:
    return _tabelas.juntar([_tabelas.em_bytes(tabela) for tabela in tabelas], pd.DataFrame)


def test_cada_tipo_de_coluna_volta_como_era():
    tabela = pd.DataFrame({
        "texto": ["a", None],
        "inteiro": [1, 2],
        "real": [1.5, np.nan],
        "logico": [True, False],
        "inteiro_com_nulo": pd.array([1, None], dtype="Int64"),
        "categoria": pd.Categorical(["x", "y"]),
        "hora": pd.Series([pd.Timestamp("2025-01-15"), pd.NaT], dtype="datetime64[s]"),
        "hora_com_fuso": pd.to_datetime(["2025-01-15T10:00", "2025-01-16T10:00"], utc=True),
        "misturada": [198, "198"],
        "valores_soltos": [
            pd.Timestamp("2025-01-15 10:00:00", tz="UTC"), datetime(2025, 1, 15, 10, tzinfo=UTC),
        ],
        "data": [date(2025, 1, 15), pd.NaT],
        "nulos": pd.Series([np.nan, None], dtype=object),
        "numpy": pd.Series([np.int64(7), "x"], dtype=object),
        "aninhada": [[{"nome": "a"}], {"chave": [1, 2]}],
    })

    lida = _ida_e_volta(tabela)

    pd.testing.assert_frame_equal(lida, tabela)
    assert [type(v) for v in lida["misturada"]] == [int, str]
    assert [valor is None for valor in lida["nulos"]] == [False, True]


def test_a_mesma_tabela_da_os_mesmos_bytes():
    tabela = pd.DataFrame({"id": ["a"], "data": [date(2025, 1, 15)]})
    assert _tabelas.em_bytes(tabela) == _tabelas.em_bytes(tabela.copy())


def test_tabela_sem_linhas_volta_com_as_colunas():
    vazia = pd.DataFrame({"id": pd.Series([], dtype=object), "n": pd.Series([], dtype="int64")})
    pd.testing.assert_frame_equal(_ida_e_volta(vazia), vazia)


def test_sem_blocos_devolve_a_vazia():
    assert _tabelas.juntar([], lambda: pd.DataFrame({"x": []})).columns.tolist() == ["x"]


def test_paginas_de_tipos_diferentes_se_juntam_como_no_concat():
    paginas = [pd.DataFrame({"codigo": [1, 2]}), pd.DataFrame({"codigo": [3]}), pd.DataFrame({"codigo": [None]})]
    lida = _ida_e_volta(*paginas)
    pd.testing.assert_frame_equal(lida, pd.concat(paginas, ignore_index=True))
    assert [type(v) for v in lida["codigo"]] == [int, int, int, type(None)]
