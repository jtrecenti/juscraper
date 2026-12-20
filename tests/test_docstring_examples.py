"""Casos de regressão do parser Google. A varredura do pacote fica em test_docstring_griffe."""

import inspect

import griffe
import pytest

from tests.test_docstring_griffe import _motivo_dos_exemplos


def problemas_da_docstring(texto: str) -> str | None:
    doc = griffe.Docstring(inspect.cleandoc(texto), parser="google")
    return _motivo_dos_exemplos(doc.value, doc.parsed)


@pytest.mark.parametrize(
    "docstring",
    [
        'Resumo.\n\n    Exemplo:\n        >>> import juscraper as jus\n    ',
        'Resumo.\n\n    Example:\n        >>> import juscraper as jus\n    ',
        'Resumo.\n\n    Examples\n    --------\n    >>> import juscraper as jus\n    ',
        'Resumo.\n\n    >>> import juscraper as jus\n    ',
        'Resumo.\n\n    Args:\n        x: Valor.\n\n            >>> x = 1\n    ',
        'Resumo.\n\n    Examples: Exemplo\n\n        >>> import juscraper as jus\n    ',
    ],
    ids=["exemplo-pt", "example-singular", "numpy", "texto-livre", "dentro-de-args", "linha-em-branco"],
)
def test_formas_que_quebram_a_referencia_sao_reprovadas(docstring):
    assert problemas_da_docstring(docstring)


def test_forma_canonica_passa_com_continuacao_saida_e_linha_em_branco():
    docstring = (
        "Resumo.\n\n"
        "    Examples: Exemplo\n"
        "        >>> dj.contar_processos(\n"
        '        ...     tribunal="TRF1",\n'
        "        ... )\n"
        "          tribunal  count\n\n"
        "        >>> # Segundo grupo\n"
        "        >>> n = 1\n\n"
        "    See also:\n"
        "        :meth:`listar_processos`.\n    "
    )
    assert problemas_da_docstring(docstring) is None
