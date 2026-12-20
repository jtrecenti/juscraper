"""Regras do schema ``InputCJSGTJMT`` que valem só para o TJMT.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``.
O download confia na entrada validada; a recusa pelo método público está em
``test_cjsg_download_api.py`` e ``test_cjsg_filters_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjmt.schemas import MAX_RESULTS, InputCJSGTJMT


@pytest.mark.parametrize("tamanho", [1, MAX_RESULTS])
def test_tamanho_pagina_aceita_ate_o_teto_da_api(tamanho):
    assert InputCJSGTJMT(pesquisa="x", tamanho_pagina=tamanho).tamanho_pagina == tamanho


def test_tamanho_pagina_acima_do_teto_da_api_e_recusado():
    with pytest.raises(ValidationError, match="less than or equal to 10000"):
        InputCJSGTJMT(pesquisa="x", tamanho_pagina=MAX_RESULTS + 1)


@pytest.mark.parametrize(
    ("campo", "valor", "mensagem"),
    [
        ("relator", "123", "relator não aceita identificadores numéricos"),
        ("orgao_julgador", " 456 ", "orgao_julgador não aceita identificadores numéricos"),
        ("classe", "123", "classe não aceita identificadores numéricos"),
        ("classe", ["Apelação Cível", "123"], "classe não aceita identificadores numéricos"),
        ("relator", "Fulano, Beltrano", "relator não aceita vírgula"),
        ("orgao_julgador", "Fulano, Beltrano", "orgao_julgador não aceita vírgula"),
        ("classe", "Apelação Cível, Agravo de Instrumento", "classe em texto não aceita vírgula"),
        ("classe", ["", " "], "classe não aceita item vazio"),
        ("classe", ["Apelação Cível", ""], "classe não aceita item vazio"),
        ("classe", ["Apelação Cível", None], "classe não aceita item vazio"),
        ("classe", {"Apelação Cível", " "}, "classe não aceita item vazio"),
        ("classe", {""}, "classe não aceita item vazio"),
        ("tipo_processo", "942", "Input should be 'Criminal', 'Civel' or 'Cível'"),
        ("tipo_processo", "Cível Criminal", "Input should be 'Criminal', 'Civel' or 'Cível'"),
        ("tipo_processo", "civel", "Input should be 'Criminal', 'Civel' or 'Cível'"),
    ],
)
def test_filtros_de_nome_invalidos_sao_recusados(campo, valor, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        InputCJSGTJMT(pesquisa="x", **{campo: valor})


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("relator", ""),
        ("relator", "2ª Câmara"),
        ("classe", ["Exceção de Incompetência, Suspeição e Impedimento"]),
        ("tipo_processo", "Criminal"),
        ("tipo_processo", "Civel"),
        ("tipo_processo", "Cível"),
    ],
)
def test_filtros_validos_passam_como_vieram(campo, valor):
    """O schema só confere; a forma da API (maiúsculas, sem acento) é do download."""
    assert getattr(InputCJSGTJMT(pesquisa="x", **{campo: valor}), campo) == valor


@pytest.mark.parametrize("valor", ["", "  ", [], set()])
def test_classe_em_branco_ou_lista_vazia_nao_filtra(valor):
    """Texto solto em branco e lista vazia são "sem filtro", como em todo filtro de lista."""
    assert InputCJSGTJMT(pesquisa="x", classe=valor).classe is None


def test_tipo_processo_vazio_nao_filtra():
    """``""`` continua aceito e vira ``None``, como antes do ``Literal``."""
    assert InputCJSGTJMT.model_validate({"pesquisa": "x", "tipo_processo": ""}).tipo_processo is None
