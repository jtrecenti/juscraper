"""Ida e volta da tabela de uma unidade em JSON com gzip (``utils/pagination/_tabelas.py``)."""
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd

from juscraper.utils.pagination import _tabelas


def _ida_e_volta(tmp_path, *tabelas: pd.DataFrame) -> pd.DataFrame:
    nomes = []
    for i, tabela in enumerate(tabelas):
        nome = f"{i:03d}{_tabelas.EXTENSAO}"
        (tmp_path / nome).write_bytes(_tabelas.em_bytes(tabela))
        nomes.append(nome)
    return _tabelas.juntar(tmp_path, nomes, pd.DataFrame)


def test_cada_tipo_de_coluna_volta_como_era(tmp_path):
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

    lida = _ida_e_volta(tmp_path, tabela)

    pd.testing.assert_frame_equal(lida, tabela)
    assert [type(v) for v in lida["misturada"]] == [int, str]
    assert [valor is None for valor in lida["nulos"]] == [False, True]  # o NaN e o None, cada um como era


def test_a_mesma_tabela_da_os_mesmos_bytes():
    """O índice guarda o sha256 dos bytes: o gzip não pode gravar a hora."""
    tabela = pd.DataFrame({"id": ["a"], "data": [date(2025, 1, 15)]})
    assert _tabelas.em_bytes(tabela) == _tabelas.em_bytes(tabela.copy())


def test_tabela_sem_linhas_volta_com_as_colunas(tmp_path):
    vazia = pd.DataFrame({"id": pd.Series([], dtype=object), "n": pd.Series([], dtype="int64")})
    pd.testing.assert_frame_equal(_ida_e_volta(tmp_path, vazia), vazia)


def test_sem_arquivo_devolve_a_vazia(tmp_path):
    assert _tabelas.juntar(tmp_path, [], lambda: pd.DataFrame({"x": []})).columns.tolist() == ["x"]


def test_paginas_de_tipos_diferentes_se_juntam_como_no_concat(tmp_path):
    """As páginas seguidas de mesmo tipo viram uma tabela só; as de outro tipo, outra, e o ``concat`` as junta."""
    paginas = [pd.DataFrame({"codigo": [1, 2]}), pd.DataFrame({"codigo": [3]}), pd.DataFrame({"codigo": [None]})]
    lida = _ida_e_volta(tmp_path, *paginas)
    pd.testing.assert_frame_equal(lida, pd.concat(paginas, ignore_index=True))
    assert [type(v) for v in lida["codigo"]] == [int, int, int, type(None)]
