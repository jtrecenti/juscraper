"""``conferir_opcoes``: a opção desconhecida ou ausente de ``**opcoes: Unpack[TypedDict]`` vira ``TypeError``."""
from typing import NotRequired, TypedDict

import pytest

from juscraper.core.base import conferir_opcoes
from juscraper.utils.pagination import baixar_paginas_pedidas
from juscraper.utils.params import validate_intervalo_datas


class _Opcoes(TypedDict):
    obrigatoria: int
    opcional: NotRequired[str]


def test_opcoes_declaradas_passam():
    conferir_opcoes("f", {"obrigatoria": 1, "opcional": "x"}, _Opcoes)
    conferir_opcoes("f", {"obrigatoria": 1}, _Opcoes)


def test_opcao_desconhecida_levanta_type_error():
    with pytest.raises(TypeError, match=r"f\(\) got unexpected keyword argument\(s\): 'obrigatora'"):
        conferir_opcoes("f", {"obrigatora": 1}, _Opcoes)


def test_opcao_obrigatoria_ausente_levanta_type_error():
    with pytest.raises(TypeError, match=r"f\(\) missing required keyword-only argument\(s\): 'obrigatoria'"):
        conferir_opcoes("f", {"opcional": "x"}, _Opcoes)


def test_helper_publico_recusa_o_nome_digitado_errado():
    with pytest.raises(TypeError, match="max_dia"):
        validate_intervalo_datas("01/01/2024", "02/01/2024", max_dia=10)  # type: ignore[call-arg]  # nome errado de propósito
    with pytest.raises(TypeError, match="sleep_tme"):
        baixar_paginas_pedidas(None, None, None, sleep_tme=0)  # type: ignore[call-arg, arg-type]  # idem
