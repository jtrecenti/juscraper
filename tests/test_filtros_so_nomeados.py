"""Contrato dos filtros que só podem ser passados por nome."""
import inspect

import pytest
import responses

import juscraper as jus
from tests._helpers import classe_da_sigla

#: Métodos públicos cujos filtros depois dos primeiros parâmetros só vão por nome desde a 0.7.0,
#: com quantos parâmetros aceitam por posição (no ``cpopg``, só o ``id_cnj``: ``download_pecas`` vai por nome).
_METODOS_SO_NOMEADOS = [
    ("TJPE", "cpopg", 1),
    ("TJTO", "cjpg", 7),
    ("TJTO", "cjpg_download", 7),
    ("TRF1", "cpopg", 1),
    ("TRF5", "cpopg", 1),
]

_POSICIONAIS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


@pytest.mark.parametrize(("sigla", "metodo", "n_posicionais"), _METODOS_SO_NOMEADOS)
@responses.activate  # sem stub: uma requisição falharia com ConnectionError, não TypeError
def test_filtro_so_nomeado_por_posicao_levanta_typeerror(sigla, metodo, n_posicionais):
    """Um argumento posicional além dos que o método aceita levanta ``TypeError`` nativo, sem requisição.

    O parâmetro seguinte aos posicionais tem de ser só nomeado: sem isso, o
    teste passaria por um ``*args`` que engolisse a posição a mais.
    """
    parametros = list(inspect.signature(getattr(classe_da_sigla(sigla.lower()), metodo)).parameters.values())[1:]
    posicionais = [parametro for parametro in parametros if parametro.kind in _POSICIONAIS]
    assert len(posicionais) == n_posicionais
    assert parametros[n_posicionais].kind is inspect.Parameter.KEYWORD_ONLY

    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper(sigla.lower()), metodo)(*[None] * (n_posicionais + 1))
    assert not responses.calls


@pytest.mark.parametrize("sigla", [
    "tjba", "tjdft", "tjes", "tjmg", "tjmt", "tjpa", "tjpb", "tjpe", "tjpi",
    "tjpr", "tjrj", "tjrn", "tjro", "tjrr", "tjrs", "tjsc", "tjto",
    "trf2", "trf4",
])
@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_so_aceita_pesquisa_e_paginas_por_posicao(sigla, metodo):
    busca = getattr(jus.scraper(sigla), metodo)
    with pytest.raises(TypeError, match="positional argument"):
        busca("dano moral", 1, None)
    with pytest.raises(TypeError, match="filtro_desconhecido"):
        busca("dano moral", 1, filtro_desconhecido=True)
    assert not responses.calls
