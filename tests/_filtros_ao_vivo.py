"""Total de uma busca ao vivo, para os testes de filtro de seleção: da página 1 crua ou da pasta de ``retomada``.

A pasta serve ao raspador cujo ``*_download`` não devolve o total da busca numa página (o TJDFT devolve os
registros já achatados; a busca categorizada do TJMG divide o total entre listas): com ``retomada=``, o laço
comum grava o total na tabela ``partes`` do banco (``utils/pagination/retomada.py``). A busca de uma página,
sem divisão por data, tem uma parte só, ou uma por lista quando o portal divide a resposta em listas que não
se repetem, e o total é a soma delas. Não serve à busca dividida por data, em que a parte da busca e as das
janelas contam os mesmos resultados.
"""
import contextlib
import sqlite3
from pathlib import Path

from juscraper.utils.pagination import RespostaJson
from juscraper.utils.pagination.retomada import BANCO


def total_da_pagina_1(resposta: RespostaJson, brutos: list | str) -> int:
    """O total que a página 1 crua de ``brutos`` traz, no caminho que o ``_RESPOSTA`` do tribunal declara."""
    assert isinstance(brutos, list)
    total = resposta.n_resultados(brutos[0])
    assert total is not None
    return total


def total_da_retomada(pasta: list | str) -> int:
    """Soma de ``n_resultados`` das partes que a coleta gravou em ``pasta``."""
    assert isinstance(pasta, str), pasta
    with contextlib.closing(sqlite3.connect(Path(pasta) / BANCO)) as con:
        totais = [n for (n,) in con.execute("SELECT n_resultados FROM partes WHERE n_resultados IS NOT NULL")]
    assert totais, f"nenhuma parte com total em {pasta}"
    return sum(totais)
