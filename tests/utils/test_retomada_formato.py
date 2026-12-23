"""Pasta de ``retomada=`` gravada por uma versão anterior: continua abrindo, lendo e retomando.

``pasta_formato_1/retomada.sqlite`` foi gravada pelo juscraper 0.7.0 (formato 1), antes da divisão do motor da
retomada em módulos, com uma unidade de cada tipo: páginas fora da ordem crescente, janela com filhas, anotação e
conclusão, lista com tabela dupla e falha com motivo, busca por cursor e o fim da divisão. O banco não muda de
formato sem mudar ``FORMATO``; este teste reprova a mudança que deixaria de abrir a pasta que o usuário já tem.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import warnings
from contextlib import closing
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from juscraper.utils.pagination import Retomada, tabela_da_retomada, tabelas_da_retomada

PASTA = Path(__file__).parent / "pasta_formato_1"


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    destino = tmp_path / "retomada"
    shutil.copytree(PASTA, destino)
    return destino


def _identidade(pasta: Path) -> dict[str, object]:
    with closing(sqlite3.connect(pasta / "retomada.sqlite")) as conn:
        identidade: dict[str, object] = json.loads(
            conn.execute("SELECT valor FROM meta WHERE chave = 'identidade'").fetchone()[0]
        )
    return identidade


def _abrir(pasta: Path) -> Retomada:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*foi gravada pelo juscraper")
        return Retomada(pasta, _identidade(pasta))


def test_pasta_gravada_pela_versao_anterior_e_lida_na_ordem(pasta):
    tabela = tabela_da_retomada(pasta, lambda _: pd.DataFrame(), tribunal="TESTE", metodo="cjsg")

    assert list(tabela["processo"]) == ["p3a", "p3b", "p1a", "p1b", "p2a", "p2b", "q1", "q2", "c1"]
    assert tabela["n"].tolist()[:6] == [30, 31, 10, 11, 20, 21]
    assert tabela["data"].iloc[0] == date(2026, 1, 3)
    assert tabela["momento"].iloc[0] == pd.Timestamp("2026-12-01 10:00", tz="America/Sao_Paulo")
    tabelas = tabelas_da_retomada(
        pasta, {"processos": pd.DataFrame, "movs": pd.DataFrame}, tribunal="TESTE", metodo="cjsg"
    )
    assert list(tabelas["processos"]["processo"]) == ["q1"]
    assert list(tabelas["movs"]["mov"]) == ["m1", "m2"]


def test_pasta_gravada_pela_versao_anterior_reabre_com_o_estado(pasta):
    retomada = _abrir(pasta)
    try:
        assert retomada.totais == (3, 25)
        assert sorted(retomada.gravadas()) == [1, 2, 3]
        assert retomada.gravadas()[3].chaves == ("p3a", "p3b")
        janela = retomada.parte("2026-01-01_2026-01-31")
        assert janela.total() == 4
        assert janela.concluida
        assert janela.filhas() == ["lista x", None]
        assert janela.anotacao() == {"rotulos": {"lista x": "Lista X"}}
        lista = janela.parte("lista x")
        assert lista.gravadas()[2].motivo == "http_500"
        assert lista.gravadas()[1].n_itens == 1
        assert retomada.parte("cursor").retomar_cursor() == (2, {"search_after": [10, "a"]})
        assert retomada.fixar_fim("2027-01-01") == "2026-12-23"

        retomada.parte("cursor").gravar(2, pd.DataFrame({"processo": ["c2"]}), None)
    finally:
        retomada.fechar()

    tabela = tabela_da_retomada(pasta, lambda _: pd.DataFrame(), tribunal="TESTE", metodo="cjsg")
    assert list(tabela["processo"])[-2:] == ["c1", "c2"]
