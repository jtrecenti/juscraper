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
from collections.abc import Callable
from pathlib import Path
from typing import Any

from juscraper.utils.pagination import Contagem, RespostaJson
from juscraper.utils.pagination.retomada import BANCO


def total_da_pagina_1(
    ler: RespostaJson | Callable[[Any], Contagem[Any] | int | None], brutos: list | str
) -> int:
    """O total que a página 1 crua de ``brutos`` traz, lido como o raspador o lê.

    ``ler`` é o ``_RESPOSTA`` do tribunal (o caminho do total na resposta JSON) ou, na resposta HTML, a função
    do download que tira o total da página (devolve a ``Contagem`` ou o número).
    """
    assert isinstance(brutos, list)
    lido = ler.n_resultados(brutos[0]) if isinstance(ler, RespostaJson) else ler(brutos[0])
    total = lido.n_resultados if isinstance(lido, Contagem) else lido
    assert total is not None
    return total


def total_da_retomada(pasta: list | str) -> int:
    """Soma de ``n_resultados`` das partes que a coleta gravou em ``pasta``."""
    assert isinstance(pasta, str), pasta
    with contextlib.closing(sqlite3.connect(Path(pasta) / BANCO)) as con:
        totais = [n for (n,) in con.execute("SELECT n_resultados FROM partes WHERE n_resultados IS NOT NULL")]
    assert totais, f"nenhuma parte com total em {pasta}"
    return sum(totais)
