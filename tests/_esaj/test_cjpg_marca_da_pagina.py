"""A marca da página do ``cjpg`` do eSAJ que não foi baixada cita a falha por ``descrever_erro``, com as notas.

O parse repete o texto da marca na mensagem do ``ColetaParcialError``
(``_esaj/parse.py::ler_diretorio``): sem as notas, quem usa não veria o que
elas trazem (``docs/_dev/falhas.md`` > **Erro original na mensagem, na cadeia e
nas notas**).
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from juscraper.courts._esaj.cjpg_parse import MARCA_PAGINA_NAO_BAIXADA
from juscraper.courts._esaj.cjpg_passadas import PaginaNaoBaixadaError, marca_da_recusa, ou_marca


def _texto_da_marca(pagina: str) -> str:
    marca = BeautifulSoup(pagina, "html.parser").find(id=MARCA_PAGINA_NAO_BAIXADA)
    assert marca is not None
    return marca.get_text()


def test_pagina_que_falhou_em_todos_os_pedidos_leva_as_notas_na_marca():
    erro = PaginaNaoBaixadaError("página 2 não baixada após 5 tentativa(s)")
    erro.add_note("Nota da falha da página.")

    def pedir() -> str:
        raise erro

    pagina = ou_marca(pedir)

    assert _texto_da_marca(pagina) == (
        "PaginaNaoBaixadaError('página 2 não baixada após 5 tentativa(s)') Nota da falha da página"
    )


def test_pagina_recusada_na_conferencia_leva_as_notas_na_marca():
    recusa = ValueError("a página repete os itens da página 1")
    recusa.add_note("Nota da conferência.")

    pagina = marca_da_recusa(2, recusa)

    assert _texto_da_marca(pagina) == (
        "página 2 recusada: ValueError('a página repete os itens da página 1') Nota da conferência"
    )
