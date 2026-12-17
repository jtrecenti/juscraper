"""Contrato dos filtros que só podem ser passados por nome."""
import inspect

import pytest
import responses

import juscraper as jus
from tests._helpers import classe_da_sigla

#: Métodos públicos cujos filtros depois dos primeiros parâmetros só vão por nome desde a 0.7.0.
_METODOS_SO_NOMEADOS = [
    ("TJBA", "cjsg"),
    ("TJBA", "cjsg_download"),
    ("TJDFT", "cjsg_download"),
    ("TJES", "cjsg"),
    ("TJES", "cjsg_download"),
    ("TJMT", "cjsg"),
    ("TJMT", "cjsg_download"),
    ("TJPB", "cjsg"),
    ("TJPB", "cjsg_download"),
    ("TJPE", "cpopg"),
    ("TJRJ", "cjsg_download"),
    ("TJRO", "cjsg"),
    ("TJRO", "cjsg_download"),
    ("TJTO", "cjsg"),
    ("TJTO", "cjsg_download"),
    ("TJTO", "cjpg"),
    ("TJTO", "cjpg_download"),
    ("TRF1", "cpopg"),
    ("TRF5", "cpopg"),
]

_POSICIONAIS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


@pytest.mark.parametrize(("sigla", "metodo"), _METODOS_SO_NOMEADOS)
@responses.activate  # sem stub: uma requisição falharia com ConnectionError, não TypeError
def test_filtro_so_nomeado_por_posicao_levanta_typeerror(sigla, metodo):
    """Um argumento posicional além dos que o método aceita levanta ``TypeError`` nativo, sem requisição.

    A contagem vem da assinatura, e o parâmetro seguinte aos posicionais tem de
    ser só nomeado: sem isso, o teste passaria por um ``*args`` que engolisse a
    posição a mais.
    """
    parametros = list(inspect.signature(getattr(classe_da_sigla(sigla.lower()), metodo)).parameters.values())[1:]
    posicionais = [parametro for parametro in parametros if parametro.kind in _POSICIONAIS]
    assert parametros[len(posicionais)].kind is inspect.Parameter.KEYWORD_ONLY

    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper(sigla.lower()), metodo)(*[None] * (len(posicionais) + 1))
    assert not responses.calls
