"""Total de uma busca ao vivo lido da pasta de ``retomada``, para os testes de filtro de seleção.

Para o raspador cujo ``*_download`` devolve os registros sem a resposta crua (e sem o total dela): com
``retomada=``, o laço comum grava o total da busca na tabela ``partes`` do banco
(``utils/pagination/retomada.py``). A busca de uma página, sem divisão por data, tem uma parte só.
"""
import contextlib
import sqlite3
from pathlib import Path

from juscraper.utils.pagination.retomada import BANCO


def total_da_retomada(pasta: object) -> int:
    """O total de resultados que a coleta gravou em ``pasta``, que o ``*_download`` com ``retomada=`` devolve."""
    assert isinstance(pasta, (str, Path)), pasta
    with contextlib.closing(sqlite3.connect(Path(pasta) / BANCO)) as con:
        totais = [n for (n,) in con.execute("SELECT n_resultados FROM partes WHERE n_resultados IS NOT NULL")]
    assert len(totais) == 1, f"esperava uma parte com total em {pasta}, achei {totais}"
    return int(totais[0])
