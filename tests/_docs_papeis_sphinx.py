"""O que outros testes usam de ``test_docs_papeis_sphinx.py``, fora dele para não os acoplar."""

#: Com ``1``, como na perna ``pytest (filtro Lua no Quarto)`` do ``tests.yml``: lá, faltar o ``quarto``
#: no PATH reprova em vez de pular, e a conferência do filtro não some do CI.
EXIGE_QUARTO = "JUSCRAPER_EXIGE_QUARTO"
