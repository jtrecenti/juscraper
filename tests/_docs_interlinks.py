"""O que outros testes usam de ``test_docs_interlinks.py``, fora dele para não os acoplar."""

import ast
from collections.abc import Iterator

from tests._ast_do_pacote import MODULO, nome_qualificado, nos_com_escopo


def _docstrings(arvore: ast.Module) -> Iterator[tuple[str, str]]:
    """Gera ``(qualname, docstring)`` do módulo e de cada classe e função."""
    texto_modulo = ast.get_docstring(arvore)
    if texto_modulo:
        yield MODULO, texto_modulo
    for escopo, no, _funcao in nos_com_escopo(arvore):
        if isinstance(no, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and (texto := ast.get_docstring(no)):
            yield nome_qualificado(escopo, no), texto
