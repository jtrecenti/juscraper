"""O que outros testes usam de ``test_docs_readme_index.py``, fora dele para não os acoplar."""

import re

# Extras do pyproject.toml que não são para quem usa a biblioteca.
EXTRAS_INTERNOS = {"dev", "docs"}


def ancora(titulo: str) -> str:
    """Identificador que o Pandoc (e o Quarto) dá ao título, pelo algoritmo de ``auto_identifiers``.

    Tira a formatação (crases e asteriscos; o ``_`` de dentro do código fica),
    a pontuação fora de ``_-.``, troca espaços por hífen, põe em minúsculas e
    descarta o que vem antes da primeira letra (acentuada também).
    """
    texto = re.sub(r"[`*]", "", titulo).lower()
    texto = "".join(c for c in texto if c.isalnum() or c.isspace() or c in "_-.")
    texto = re.sub(r"\s+", "-", texto.strip())
    inicio = next((i for i, c in enumerate(texto) if c.isalpha()), len(texto))
    return texto[inicio:] or "section"
