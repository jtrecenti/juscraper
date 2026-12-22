"""O que outros testes usam de ``test_docs_readme_index.py``, fora dele para não os acoplar."""

EXTRAS_INTERNOS: dict[str, str] = {
    "dev": "ferramentas de quem desenvolve (pytest, linters, mypy), não de quem usa a biblioteca",
    "docs": "gera o site da documentação, não muda o que a biblioteca faz",
}
"""Extras do pyproject.toml que não são para quem usa a biblioteca -> motivo."""
