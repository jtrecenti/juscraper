"""Propriedades dos parâmetros públicos: ``paginas``, tamanho de página, aliases de data e de pesquisa."""
from __future__ import annotations

import re
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import TypeAdapter, ValidationError

from juscraper.core.base import exigir_inteiro_positivo
from juscraper.schemas import InteiroSemBool, TamanhoPagina
from juscraper.schemas.mixins import PaginasMixin
from juscraper.utils.params import (
    DATE_ALIAS_TO_CANONICAL,
    DATE_CANONICAL,
    normalize_datas,
    normalize_paginas,
    normalize_pesquisa,
)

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
    paginas.insert(min(posicao, len(paginas)), valor)  # type: ignore[arg-type]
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


_FONTES_POR_CANONICO = {
    canonico: [canonico, *(alias for alias, alvo in DATE_ALIAS_TO_CANONICAL.items() if alvo == canonico)]
    for canonico in DATE_CANONICAL
}


@st.composite
def _fontes_em_conflito(draw: st.DrawFn) -> tuple[str, list[str]]:
    canonico = draw(st.sampled_from(sorted(_FONTES_POR_CANONICO)))
    fontes = _FONTES_POR_CANONICO[canonico]
    nomes = draw(st.lists(st.sampled_from(fontes), min_size=2, max_size=len(fontes), unique=True))
    return canonico, nomes


@given(_fontes_em_conflito(), st.data())
def test_conflito_de_datas_cita_os_nomes_que_o_usuario_passou(
    conflito: tuple[str, list[str]], data: st.DataObject
) -> None:
    """A mensagem de nomes em conflito cita exatamente os nomes passados, e o canônico só como sugestão.

    Corrigido em 07d53e2e (#193): ``data_inicio`` com ``data_julgamento_de``
    citava ``data_julgamento_inicio``, que o usuário nunca escreveu.
    """
    canonico, nomes = conflito
    kwargs = {nome: data.draw(st.sampled_from(["01/01/2024", "2024-01-01"])) for nome in nomes}
    with pytest.raises(ValueError, match=f"Use apenas '{canonico}'") as erro:
        normalize_datas(**kwargs)
    citados = re.findall(r"'([a-z_]+)'", str(erro.value).split(" ao mesmo tempo")[0])
    assert sorted(citados) == sorted(nomes)


@given(st.sampled_from([nome for fontes in _FONTES_POR_CANONICO.values() for nome in fontes]))
def test_uma_fonte_de_data_vai_para_o_canonico(nome: str) -> None:
    """Um nome só vai para o canônico, com ``DeprecationWarning`` só quando é alias."""
    canonico = DATE_ALIAS_TO_CANONICAL.get(nome, nome)
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        resultado = normalize_datas(**{nome: "01/01/2024"})
    assert resultado == {chave: "01/01/2024" if chave == canonico else None for chave in DATE_CANONICAL}
    assert [aviso.category for aviso in avisos] == ([] if nome == canonico else [DeprecationWarning])


@given(st.sampled_from(["query", "termo"]), st.one_of(st.text(), st.integers()))
def test_alias_de_pesquisa_vira_texto_com_aviso(alias: str, valor: object) -> None:
    """``query``/``termo`` viram a ``pesquisa`` em texto com ``DeprecationWarning``; com ``pesquisa`` junto, erro.

    É o contrato em que se apoiam as correções do alias no auto-chunk do eSAJ
    (66a0b538) e na janela curta do cjsg do TJSP (ec9ed01c).
    """
    with pytest.warns(DeprecationWarning, match=alias):
        assert normalize_pesquisa(None, **{alias: valor}) == str(valor)
    with pytest.raises(ValueError, match="ao mesmo tempo"):
        normalize_pesquisa("outra", **{alias: valor})
