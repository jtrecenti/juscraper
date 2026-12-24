"""O que outros testes usam de ``test_docs_referencia.py``, fora dele para não os acoplar."""

# Com "1", os testes que leem o HTML de docs/_build/html reprovam em vez de pular
# quando o site não foi gerado (a perna ``site`` do tests.yml gera antes).
EXIGE_SITE = "JUSCRAPER_EXIGE_SITE"
