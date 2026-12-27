"""A consulta de uma lista vazia de processos devolve a tabela vazia, com as mesmas colunas com e sem ``retomada``.

No TRF5, no TJPE e no TRF6, a tabela vazia saía sem colunas, e a leitura da pasta levantava ``KeyError: 'processo'``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from tests._numeros_de_processo_nas_consultas import CONSULTAS
from tests.jusbr._raspador import raspador_autenticado as _jusbr
from tests.pdpj._raspador import _mk_scraper as _pdpj

DO_PJE_E_DO_TRF6 = [(sigla, metodo) for sigla, metodo, _coluna in CONSULTAS if sigla != "pdpj"]
"""As consultas em que a pasta passa pela leitura comum e que têm ``*_download`` e ``*_parse``."""

METODOS = [
    *((sigla, metodo) for sigla, metodo, _coluna in CONSULTAS),
    ("jusbr", "cpopg"),
    ("tjmg", "cposg"),
    ("tjsp", "cposg"),
    *((sigla, "cpopg") for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")),
    *(
        (sigla, "vinculos")
        for sigla in ("tjac", "tjal", "tjam", "tjce", "tjmg", "tjms", "tjpe", "tjsp", "trf1", "trf3", "trf5", "trf6")
    ),
    *(("jus", funcao) for funcao in ("cpopg", "cposg", "vinculos")),
]


def _raspador(sigla: str) -> Any:
    proprios = {"jus": lambda: jus, "jusbr": _jusbr, "pdpj": _pdpj}
    return proprios[sigla]() if sigla in proprios else jus.scraper(sigla)


def _colunas(resultado: pd.DataFrame | dict[str, pd.DataFrame]) -> dict[str, list[str]]:
    """As colunas de cada tabela do resultado, todas sem linha."""
    tabelas = resultado if isinstance(resultado, dict) else {"": resultado}
    assert all(tabela.empty for tabela in tabelas.values())
    return {nome: list(tabela.columns) for nome, tabela in tabelas.items()}


@responses.activate
@pytest.mark.parametrize(("sigla", "metodo"), METODOS, ids=[".".join(caso) for caso in METODOS])
def test_lista_vazia_da_a_mesma_tabela_com_e_sem_retomada(sigla: str, metodo: str, tmp_path: Path):
    consultar = getattr(_raspador(sigla), metodo)

    assert _colunas(consultar([], retomada=tmp_path / "pasta")) == _colunas(consultar([]))
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize(("sigla", "metodo"), DO_PJE_E_DO_TRF6, ids=[".".join(caso) for caso in DO_PJE_E_DO_TRF6])
def test_download_e_parse_da_lista_vazia_trazem_as_colunas_do_processo(sigla: str, metodo: str, tmp_path: Path):
    raspador = _raspador(sigla)
    with pytest.warns(UserWarning, match="entrada_invalida"):
        com_linha = getattr(raspador, metodo)(["123"])

    pasta = getattr(raspador, f"{metodo}_download")([], retomada=tmp_path / "pasta")

    ler = getattr(raspador, f"{metodo}_parse")
    assert _colunas(ler(pasta)) == {"": list(com_linha.columns)}
    # A lista de brutos não diz o motivo de cada falha.
    assert _colunas(ler([], [])) == {"": [coluna for coluna in com_linha.columns if coluna != "motivo_falha"]}
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize("sigla", ["trf1", "trf3", "trf5", "tjpe"])
def test_lista_vazia_com_pecas_traz_as_colunas_das_pecas(sigla: str, tmp_path: Path):
    consultar = _raspador(sigla).cpopg
    pecas = {"download_pecas": True, "diretorio": tmp_path / "pecas"}

    colunas = _colunas(consultar([], retomada=tmp_path / "pasta", **pecas))

    assert colunas == _colunas(consultar([], **pecas))
    assert colunas[""][-3:] == ["motivo_falha", "pecas", "pecas_falhas"]
