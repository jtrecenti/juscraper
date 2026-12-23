"""Propriedades dos parâmetros públicos: ``paginas``, tamanho de página e datas canônicas."""
from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import TypeAdapter, ValidationError

from juscraper.common.datas import DATE_CANONICAL
from juscraper.core.base import exigir_inteiro_positivo
from juscraper.schemas import InteiroSemBool, TamanhoPagina
from juscraper.schemas.mixins import PaginasMixin
from juscraper.utils.params import normalize_datas, normalize_paginas

_TIPOS_INTEIROS_DO_NUMPY = (np.int8, np.int16, np.int32, np.int64, np.uint8, np.uint16, np.uint32, np.uint64)
_BOOLEANOS = st.sampled_from([True, False, np.True_, np.False_])
_INTEIRO_SEM_BOOL = TypeAdapter(InteiroSemBool)
_TAMANHO_PAGINA = TypeAdapter(TamanhoPagina)


@st.composite
def _inteiro_do_numpy(draw: st.DrawFn, minimo: int = 0, maximo: int = 120) -> Any:
    tipo = draw(st.sampled_from(_TIPOS_INTEIROS_DO_NUMPY))
    return tipo(draw(st.integers(min_value=minimo, max_value=maximo)))


@given(_BOOLEANOS)
def test_booleano_nunca_vira_pagina_nem_tamanho(valor: object) -> None:
    """``True`` e ``numpy.True_`` são recusados em ``paginas``, ``tamanho_pagina`` e afins, em vez de virar 1.

    Corrigido em 07ff2f16 (#503), f158f473 e bd55c126: ``bool`` herda de
    ``int``, e o pydantic coage ``numpy.bool_`` para ``int``.
    """
    if isinstance(valor, bool):  # ``numpy.bool_`` já não é ``Integral``: o ``normalize_paginas`` recusa pelo tipo.
        with pytest.raises(TypeError, match="bool não vale"):
            normalize_paginas(valor)
    with pytest.raises(ValidationError):
        _INTEIRO_SEM_BOOL.validate_python(valor)
    with pytest.raises(ValidationError):
        _TAMANHO_PAGINA.validate_python(valor)
    with pytest.raises(TypeError, match="inteiro maior que zero"):
        exigir_inteiro_positivo("max_retries", valor)


@given(_BOOLEANOS, st.lists(st.integers(min_value=1, max_value=50), max_size=4), st.integers(min_value=0, max_value=4))
def test_booleano_dentro_da_lista_de_paginas_e_recusado(valor: object, paginas: list[int], posicao: int) -> None:
    """``paginas=[1, True]`` é recusado: o ``bool`` escondido na lista também virava a página 1 (f158f473)."""
    paginas.insert(min(posicao, len(paginas)), valor)  # type: ignore[arg-type]  # o bool na lista é o caso testado
    with pytest.raises(ValidationError):
        PaginasMixin(paginas=paginas)


@given(_inteiro_do_numpy())
def test_inteiro_do_numpy_vale_como_inteiro(valor: Any) -> None:
    """``numpy.int64`` (de um DataFrame, por exemplo) vale o mesmo que o ``int`` em ``paginas`` e tamanhos.

    Corrigido em f158f473: ``normalize_paginas`` recusava ``numpy.int64``, ao
    contrário de ``tamanho_pagina``.
    """
    assert normalize_paginas(valor) == range(1, int(valor) + 1)
    assert _INTEIRO_SEM_BOOL.validate_python(valor) == int(valor)
    if valor >= 1:
        assert _TAMANHO_PAGINA.validate_python(valor) == int(valor)
        exigir_inteiro_positivo("max_retries", valor)
    else:
        with pytest.raises(ValidationError):
            _TAMANHO_PAGINA.validate_python(valor)


@given(st.sampled_from(DATE_CANONICAL), st.sampled_from(["01/01/2024", "2024-01-01"]))
def test_data_canonica_passa_intacta(nome: str, valor: str) -> None:
    """Cada data canônica sai com o próprio valor, e as outras saem ``None``."""
    assert normalize_datas(**{nome: valor}) == {chave: valor if chave == nome else None for chave in DATE_CANONICAL}
