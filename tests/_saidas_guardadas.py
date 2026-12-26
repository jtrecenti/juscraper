"""A saída do pacote sobre um sample, lida uma vez por sessão do pytest e repartida entre os workers do xdist.

Uma dúzia de contratos confere, cada um, a saída de todos os parsers sobre todos os samples
(``tests/schemas/_output_columns.py::resultados_lidos``). A saída é a mesma, e lê-la de novo em cada contrato era um
quinto do tempo da suíte. Aqui, o primeiro que a pede a calcula e a grava em ``pickle`` na pasta temporária da sessão;
os demais a leem de lá. A pasta nasce vazia a cada sessão, então o resultado guardado é sempre o do código em teste, e
cada chamada recebe a própria cópia: o teste que altera a tabela não muda a dos outros.

Na mutação, nada é guardado: o mutmut liga ao código só o teste que o chamou, e o teste que lesse a saída guardada por
outro não rodaria contra os mutantes. O ``tests/conftest.py`` não cria a pasta quando acha :data:`VARIAVEL_DO_MUTMUT`.
"""

import contextlib
import os
import pickle
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

#: O mutmut a põe no ambiente antes de toda rodada do pytest, com o mutante ou a etapa.
VARIAVEL_DO_MUTMUT = "MUTANT_UNDER_TEST"
#: A pasta das saídas guardadas, criada pelo ``tests/conftest.py``; sem ela, cada chamada calcula a sua.
VARIAVEL_DAS_SAIDAS = "JUSCRAPER_SAIDAS_DOS_SAMPLES"

_T = TypeVar("_T")


def saida_guardada(nome: str, calcular: Callable[[], _T]) -> _T:
    """``calcular()``, ou uma cópia do que outro teste da sessão já calculou com o mesmo ``nome``.

    O erro de ``calcular`` sobe e não é guardado: todo teste que pede a saída o vê.
    """
    pasta = os.environ.get(VARIAVEL_DAS_SAIDAS)
    if pasta is None:
        return calcular()
    guardado = Path(pasta) / f"{nome}.pickle"
    # No Windows, o arquivo que outro worker lê ou troca dá ``PermissionError``: aí vale a saída calculada aqui.
    try:
        conteudo = guardado.read_bytes()
    except (FileNotFoundError, PermissionError):
        conteudo = pickle.dumps(calcular(), protocol=pickle.HIGHEST_PROTOCOL)
        # Outro worker pode calcular a mesma saída ao mesmo tempo: a troca do arquivo inteiro não deixa ler pela metade.
        with tempfile.NamedTemporaryFile(dir=pasta, delete=False) as provisorio:
            provisorio.write(conteudo)
        with contextlib.suppress(PermissionError):
            Path(provisorio.name).replace(guardado)
    saida: _T = pickle.loads(conteudo)
    return saida
