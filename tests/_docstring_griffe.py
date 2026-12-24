"""O que outros testes usam de ``test_docstring_griffe.py``, fora dele para não os acoplar."""

import re

import griffe


def _motivo_dos_exemplos(texto: str, secoes: list[griffe.DocstringSection]) -> str | None:
    """Confere se cada prompt virou código, inclusive dentro de seções como Args."""
    exemplos = [secao for secao in secoes if isinstance(secao, griffe.DocstringSectionExamples)]
    if not exemplos and ">>>" not in texto:
        return None
    if any(secao.title != "Exemplo" for secao in exemplos):
        return "usar o título 'Examples: Exemplo'"
    prompts = re.compile(r"^[ \t]*>>>", re.MULTILINE)
    lidos = sum(
        len(prompts.findall(bloco))
        for secao in exemplos
        for tipo, bloco in secao.value
        if tipo is griffe.DocstringSectionKind.examples
    )
    if lidos != len(prompts.findall(texto)):
        return "exemplo >>> fora de 'Examples: Exemplo'"
    return None
