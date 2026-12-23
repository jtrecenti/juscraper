"""``e_data_ausente`` e ``esvaziar_data_ausente``: a data que o backend grava no lugar da que falta.

Os marcadores medidos ficam em ``DATA_AUSENTE`` do ``parse.py`` de cada
tribunal; o contrato de cada um, em ``tests/test_data_ausente_na_saida.py``.
"""
from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd
import pytest

from juscraper.common.datas import e_data_ausente
from juscraper.core.tabelas import coerce_iso_date_columns, esvaziar_data_ausente

EPOCA = date(1970, 1, 1)


@pytest.mark.parametrize(
    ("valor", "marcador"),
    [
        ("1970-01-01", EPOCA),
        ("1970-01-01T00:00:00", EPOCA),
        ("1970-01-01T00:00:00.000Z", EPOCA),
        (" 1970-01-01 ", EPOCA),
        ("0001-01-01T00:00:00", date(1, 1, 1)),
        ("30/12/1899", date(1899, 12, 30)),
        ("30/12/1899 00:00", date(1899, 12, 30)),
        ("01/01/1900", date(1900, 1, 1)),
        (EPOCA, EPOCA),
        (datetime(1970, 1, 1, 3, tzinfo=UTC), EPOCA),
        (pd.Timestamp("1970-01-01"), EPOCA),
    ],
)
def test_reconhece_o_marcador_em_toda_forma(valor, marcador):
    assert e_data_ausente(valor, marcador)


@pytest.mark.parametrize(
    "valor",
    [
        None,
        float("nan"),
        pd.NaT,
        0,
        "",
        "1970-01-01",  # o marcador de outro backend não é este
        "31/12/1899",
        "dia 30/12/1899",
        date(1899, 12, 31),
        pd.Timestamp("2024-01-01"),
    ],
)
def test_nao_confunde_outra_data_nem_o_vazio(valor):
    assert not e_data_ausente(valor, date(1899, 12, 30))


def test_marcador_sai_igual_a_celula_sem_data():
    """Aplicada antes da conversão, a data-marcador e o ``null`` saem iguais; as outras ficam."""
    df = pd.DataFrame({
        "data_julgamento": ["1970-01-01", None, "2024-05-02", "1970-01-01T00:00:00"],
        "ementa": ["1970-01-01", "a", "b", "c"],
    })

    esvaziar_data_ausente(df, ["data_julgamento", "coluna_que_nao_existe"], EPOCA)
    coerce_iso_date_columns(df, ["data_julgamento"], com_hora=True)

    assert df["data_julgamento"].isna().tolist() == [True, True, False, True]
    assert df["data_julgamento"].iloc[2] == date(2024, 5, 2)
    assert df["ementa"].iloc[0] == "1970-01-01"  # só as colunas pedidas


def test_tabela_vazia_passa():
    df = pd.DataFrame(columns=["data_julgamento"])
    assert esvaziar_data_ausente(df, ["data_julgamento"], EPOCA).empty
