"""Leitura de uma célula da tabela de entrada (um DataFrame do usuário, que pode ter voltado de CSV ou parquet).

O rótulo dos downloads em lote (:func:`~juscraper.utils.lote.rotulo_da_linha`),
os códigos do eSAJ e do TSE e os ids do STM, do PDPJ e do JusBR leem a célula
por aqui, e a mesma célula dá o mesmo resultado em todos. O item nos avisos de
falhas dos lotes sai de :func:`rotulo_da_celula`. O módulo não depende
de outro do juscraper, para os schemas e os agregadores o importarem sem
carregar o laço dos lotes.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any, TypeGuard

if TYPE_CHECKING:
    import numpy as np


def celula_vazia(valor: object) -> bool:
    """Diz se a célula está vazia: ``None``, ``NaN``, ``NaT``, ``pd.NA`` ou texto em branco.

    O ``NaN`` do numpy (``np.float32``, ``np.float64``) também conta, e o
    valor que não é escalar (uma lista), não.
    """
    if isinstance(valor, str):
        return not valor.strip()
    # Só quem lê uma célula precisa carregar a implementação do pandas.
    pd = import_module("pandas")
    return bool(pd.api.types.is_scalar(valor) and pd.isna(valor))


def texto_da_celula(valor: object) -> str | None:
    """O texto da célula, como código ou rótulo; ``""`` na vazia, ``None`` no ``bool``.

    A célula vazia (:func:`celula_vazia`) sai ``""``; o texto, sem os
    espaços das pontas. O ``float`` de valor inteiro, também o do numpy (o
    código de uma coluna lida de CSV ou parquet com célula vazia), sai sem o
    ``.0`` enquanto o tipo guarda o inteiro exato (:func:`_inteiro_exato`).
    O ``bool`` não é código nem rótulo e sai ``None``: quem lê o código o
    recusa, e o rótulo passa à coluna seguinte.

    Examples: Exemplo
        >>> import numpy as np
        >>> texto_da_celula(np.float32(3834193.0)), texto_da_celula(" 12 "), texto_da_celula(float("nan"))
        ('3834193', '12', '')
        >>> texto_da_celula(True) is None
        True
    """
    if isinstance(valor, str):
        return valor.strip()
    if celula_vazia(valor):
        return ""
    np = import_module("numpy")
    if isinstance(valor, (bool, np.bool_)):
        return None
    if _inteiro_exato(valor):
        return str(int(valor))
    return str(valor)


ROTULO_DA_CELULA_VAZIA = "(vazio)"
"""Como a célula vazia aparece nos avisos de falhas dos itens: ``processo (vazio): entrada_invalida``."""


def rotulo_da_celula(valor: object) -> str:
    """O item da coleção (o número, o id) nos avisos de falhas: o texto da célula, ou :data:`ROTULO_DA_CELULA_VAZIA`.

    Sem ele, ``str`` escreveria a célula vazia como ``None`` ou ``nan``,
    conforme ela tivesse passado ou não por um DataFrame.

    Examples: Exemplo
        >>> rotulo_da_celula(None), rotulo_da_celula(float("nan")), rotulo_da_celula(" 123 ")
        ('(vazio)', '(vazio)', '123')
    """
    if celula_vazia(valor):
        return ROTULO_DA_CELULA_VAZIA
    return texto_da_celula(valor) or str(valor)


def _inteiro_exato(valor: object) -> TypeGuard[float | np.floating[Any]]:
    """``float`` (também o do numpy) de valor inteiro abaixo de onde o tipo começa a arredondar inteiros.

    A partir de ``2 ** (mantissa + 1)`` o tipo pula inteiros, e o valor lido
    pode ser o vizinho do código gravado: no ``np.float32`` (``2 ** 24``,
    16.777.216), o ``cdAcordao`` 20401627 do TJSP vira 20401628. Esse valor
    fica com o texto do ``float`` (``20401628.0`` ou ``2.0401628e+07``,
    conforme o numpy), que nenhum código aceita.
    """
    np = import_module("numpy")
    if not isinstance(valor, (float, np.floating)):
        return False
    numero = float(valor)
    return numero.is_integer() and abs(numero) < 2 ** int(np.finfo(type(valor)).nmant + 1)
