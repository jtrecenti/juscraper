"""Casos de TJPR no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpr.download import _contagem, baixar_paginas
from juscraper.courts.tjpr.parse import cjsg_parse
from juscraper.courts.tjpr.schemas import InputCJSGTJPR
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, responder, texto_do_sample, trocar_o_ultimo
from tests.tjpr._inteiro_teor_contract import pagina_das_selecionadas, trechos_da_lista

_INP = InputCJSGTJPR(pesquisa="dano moral")


def _baixar(pagina_1: str, inp: InputCJSGTJPR = _INP) -> object:
    """Os três pedidos: a home, que abre a sessão, a página 1 e as ementas dela."""
    ementas = pagina_das_selecionadas(list(trechos_da_lista()))
    return baixar_paginas(inp, request_fn=responder("", pagina_1, ementas), ler_parcial=cjsg_parse)


CASOS = (
    CasoDeConferencia(
        "sem 'registro(s) encontrado(s)'",
        texto_do_sample("tjpr", "cjsg/results_normal_page_01.html"),
        mutacao_que_troca("registro(s) encontrado(s)", "itens na lista"),
        _contagem,
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com \"6 registro(s) encontrado(s)\" e sem linhas",
        texto_do_sample("tjpr", "cjsg/single_page.html"),
        mutacao_que_troca('name="idsSelecionados', 'name="outroCampo'),
        _baixar,
    ),
    CasoDeConferencia(
        "página 1 com uma linha a menos que as 50 por página",
        texto_do_sample("tjpr", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo('name="idsSelecionados', 'name="outroCampo'),
        lambda pagina_1: _baixar(pagina_1, InputCJSGTJPR(pesquisa="dano moral", paginas=[1])),
        pagina_cheia=True,
    ),
)
