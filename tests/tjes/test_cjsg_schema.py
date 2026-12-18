"""Regras dos schemas ``InputCJSGTJES``/``InputCJPGTJES`` que valem so para o TJES.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``.
"""
from __future__ import annotations

from typing import get_args

import pytest
from pydantic import ValidationError

from juscraper.courts.tjes.schemas import (
    ORDENACOES_POR_CORE,
    InputCJPGTJES,
    InputCJSGTJES,
    OrdenacaoCJPG,
    OrdenacaoCJSG,
)


@pytest.mark.parametrize("core", sorted(ORDENACOES_POR_CORE.keys() - {"pje1g"}))
def test_tjes_cjsg_ordenacao_aceita_so_as_opcoes_do_core(core):
    aceitas = set(ORDENACOES_POR_CORE[core])
    todas = set(get_args(OrdenacaoCJSG))
    for valor in aceitas:
        InputCJSGTJES.model_validate({"pesquisa": "x", "core": core, "ordenacao": valor})
    for valor in todas - aceitas:
        with pytest.raises(ValidationError, match="nao existe no core"):
            InputCJSGTJES.model_validate({"pesquisa": "x", "core": core, "ordenacao": valor})
    assert InputCJSGTJES(pesquisa="x", core=core).ordenacao is None


def test_tjes_cjsg_ordenacao_cobre_as_opcoes_de_todos_os_cores():
    opcoes = {v for valores in ORDENACOES_POR_CORE.values() for v in valores}
    assert opcoes == set(get_args(OrdenacaoCJSG))
    assert set(ORDENACOES_POR_CORE["pje1g"]) == set(get_args(OrdenacaoCJPG))


@pytest.mark.parametrize("core", ["pje1g", "outro"])
def test_tjes_cjsg_core_fora_do_segundo_grau_aponta_o_cjpg(core):
    with pytest.raises(ValidationError, match=rf"cjsg nao suporta core='{core}'.*use cjpg\(\)"):
        InputCJSGTJES(pesquisa="x", core=core)


@pytest.mark.parametrize("core", sorted(ORDENACOES_POR_CORE.keys() - {"pje1g"}))
def test_tjes_cjsg_core_de_segundo_grau_passa(core):
    assert InputCJSGTJES(pesquisa="x", core=core).core == core


def test_tjes_cjsg_core_legado_recusa_os_filtros_que_nao_tem():
    with pytest.raises(ValidationError, match=r"classe, assunto nao existe\(m\) no core 'legado'"):
        InputCJSGTJES(pesquisa="x", core="legado", classe="Apelação Cível", assunto="Dano Moral")
    with pytest.raises(ValidationError, match=r"jurisdicao nao existe\(m\) no core 'turma_recursal_legado'"):
        InputCJSGTJES(pesquisa="x", core="turma_recursal_legado", classe="Recurso Inominado", jurisdicao="j")


@pytest.mark.parametrize("core", ["legado", "turma_recursal_legado"])
def test_tjes_cjsg_core_legado_aceita_relator_e_orgao(core):
    inp = InputCJSGTJES(pesquisa="x", core=core, relator="FULANO", orgao_julgador="SEGUNDA CÂMARA CÍVEL")
    assert (inp.relator, inp.orgao_julgador) == ("FULANO", "SEGUNDA CÂMARA CÍVEL")
    assert InputCJSGTJES(pesquisa="x", core="turma_recursal_legado", classe="Recurso Inominado").classe


@pytest.mark.parametrize("core", ["pje2g", "pje2g_mono"])
def test_tjes_cjsg_core_pje_aceita_todos_os_filtros(core):
    inp = InputCJSGTJES(pesquisa="x", core=core, classe="c", assunto="a", jurisdicao="j")
    assert (inp.classe, inp.assunto, inp.jurisdicao) == ("c", "a", "j")


def test_tjes_comarca_so_no_cjpg():
    assert InputCJPGTJES(pesquisa="x", comarca="Vitória").comarca == "Vitória"
    with pytest.raises(ValidationError, match="comarca"):
        InputCJSGTJES.model_validate({"pesquisa": "x", "comarca": "Vitória"})
