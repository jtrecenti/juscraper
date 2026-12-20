"""Regras dos schemas ``InputCJSGTJES``/``InputCJPGTJES`` que valem so para o TJES.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``.
"""
from __future__ import annotations

from typing import get_args

import pytest
from pydantic import ValidationError

from juscraper.courts.tjes.schemas import (
    CAMPOS_POR_CORE,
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


@pytest.mark.parametrize("core", sorted(CAMPOS_POR_CORE.keys() - {"pje1g"}))
@pytest.mark.parametrize("filtro", ["relator", "orgao_julgador", "classe", "assunto", "jurisdicao"])
def test_tjes_cjsg_aceita_so_os_filtros_do_core(core, filtro):
    """O filtro que o core não tem viraria busca no texto no Solr; o schema o recusa."""
    if filtro in CAMPOS_POR_CORE[core]:
        assert getattr(InputCJSGTJES.model_validate({"pesquisa": "x", "core": core, filtro: "v"}), filtro) == "v"
    else:
        with pytest.raises(ValidationError, match=rf"{filtro} nao existe\(m\) no core '{core}'"):
            InputCJSGTJES.model_validate({"pesquisa": "x", "core": core, filtro: "v"})


def test_tjes_campos_por_core_sao_campos_do_schema():
    """Toda chave de ``CAMPOS_POR_CORE`` é campo do schema que consulta o core."""
    for core, campos in CAMPOS_POR_CORE.items():
        schema = InputCJPGTJES if core == "pje1g" else InputCJSGTJES
        assert set(campos) <= set(schema.model_fields), core


def test_tjes_cjsg_filtro_em_branco_no_core_sem_o_campo_passa():
    """O nome em branco não vai ao servidor, e o core sem o campo não tem o que recusar."""
    assert InputCJSGTJES(pesquisa="x", core="legado", classe="  ").classe == "  "
