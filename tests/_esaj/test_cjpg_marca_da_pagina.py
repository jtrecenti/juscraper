"""A marca da página do ``cjpg`` do eSAJ que não foi baixada cita a falha por ``descrever_erro``, com as notas.

O parse repete o texto da marca na mensagem do ``ColetaParcialError``
(``_esaj/parse.py::ler_diretorio``): sem as notas, quem usa não veria o que
elas trazem (``docs/_dev/falhas.md`` > **Erro original na mensagem, na cadeia e
nas notas**).
"""
from __future__ import annotations

from unittest.mock import Mock

import requests
from bs4 import BeautifulSoup

from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts._esaj import cjpg_download
from juscraper.courts._esaj.cjpg_download import PaginaNaoBaixadaError, _baixar_pagina, _conferida
from juscraper.courts._esaj.cjpg_parse import MARCA_PAGINA_NAO_BAIXADA


def _texto_da_marca(pagina: str) -> str:
    marca = BeautifulSoup(pagina, "html.parser").find(id=MARCA_PAGINA_NAO_BAIXADA)
    assert marca is not None
    return marca.get_text()


def test_pagina_que_falhou_em_todos_os_pedidos_leva_as_notas_na_marca(monkeypatch):
    erro = PaginaNaoBaixadaError("página 2 não baixada após 5 tentativa(s)")
    erro.add_note("Nota da falha da página.")

    def pedir(*_args: object) -> str:
        raise erro

    monkeypatch.setattr(cjpg_download, "_pedir_pagina", pedir)

    pagina = _baixar_pagina(Mock(spec=requests.Session), "https://esaj.exemplo/cjpg", 2, IntervaloEntrePedidos(), 0)

    assert _texto_da_marca(pagina) == (
        "PaginaNaoBaixadaError('página 2 não baixada após 5 tentativa(s)') Nota da falha da página"
    )


def test_pagina_recusada_na_conferencia_leva_as_notas_na_marca():
    recusa = ValueError("a página repete os itens da página 1")
    recusa.add_note("Nota da conferência.")
    conferencia = Mock()
    conferencia.conferir.side_effect = recusa

    pagina = _conferida(conferencia, 2, "<html><body></body></html>")

    assert _texto_da_marca(pagina) == (
        "página 2 recusada: ValueError('a página repete os itens da página 1') Nota da conferência"
    )
