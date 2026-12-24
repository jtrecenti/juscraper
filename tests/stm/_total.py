"""Total de uma página baixada do STM, para os testes ao vivo de filtro."""
from juscraper.courts.stm.download import total_de_documentos


def total_da_pagina(html: str) -> int:
    """O contador de uma página da aba de jurisprudência ou de processos (0 no aviso de busca vazia)."""
    total = total_de_documentos(html)
    assert total is not None, "a página não traz o contador nem o aviso de busca vazia"
    return total
