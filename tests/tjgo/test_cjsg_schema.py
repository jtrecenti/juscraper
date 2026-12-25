"""Regras do schema ``InputCJSGTJGO`` que valem so para o TJGO.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from juscraper.courts.tjgo.schemas import ORGAOS_POR_INSTANCIA_E_AREA, InputCJSGTJGO, OutputCJSGTJGO
from tests._helpers import load_sample


def test_tjgo_codigos_dos_seletores_viram_texto():
    """Os três códigos aceitam inteiro e vão ao POST como texto; o padrão é ``"0"``, todos."""
    inp = InputCJSGTJGO.model_validate({"pesquisa": "x", "id_instancia": 15, "id_area": 1, "id_serventia_subtipo": 14})
    assert (inp.id_instancia, inp.id_area, inp.id_serventia_subtipo) == ("15", "1", "14")
    padrao = InputCJSGTJGO(pesquisa="x")
    assert (padrao.id_instancia, padrao.id_area, padrao.id_serventia_subtipo) == ("0", "0", "0")


@pytest.mark.parametrize("campo", ["id_instancia", "id_area", "id_serventia_subtipo"])
@pytest.mark.parametrize("valor", [None, "", " ", "4", [1]])
def test_tjgo_codigo_vazio_ou_de_outro_tipo_e_recusado_no_proprio_campo(campo, valor):
    """O erro aponta o campo, e não a combinação conferida pelo modelo inteiro."""
    with pytest.raises(ValidationError) as erro:
        InputCJSGTJGO.model_validate({"pesquisa": "x", campo: valor})
    assert erro.value.errors()[0]["loc"] == (campo,)


def _tipos_do_script_tjgo() -> list[tuple[str, str, str]]:
    """``(areaId, servTipoId, codigo)`` do array ``tipos`` do script do formulário do TJGO."""
    script = load_sample("tjgo", "cjsg/consulta_jurisprudencia.js", encoding="latin-1")
    tipos = script.split("const tipos", 1)[1].split("];", 1)[0]
    return re.findall(r'"areaId": "(\d+)", "servTipoId": "(\d+)", "codigo": "(\d+)"', tipos)


def test_tjgo_id_instancia_bate_com_o_seletor_do_projudi():
    """O ``Literal`` traz as opções do seletor "Instância" do formulário atual."""
    html = load_sample("tjgo", "cjsg/recusada.html", encoding="latin-1")
    select = re.search(r'<select id="Id_Instancia".*?</select>', html, re.S)
    assert select is not None
    opcoes = set(re.findall(r'<option value="(\d+)"', select.group(0)))
    aceitos = set(get_args(InputCJSGTJGO.model_fields["id_instancia"].annotation))
    assert aceitos == opcoes


def test_tjgo_orgaos_por_instancia_e_area_batem_com_o_script_do_projudi():
    """A tabela que confere ``id_serventia_subtipo`` e as combinacoes vem do array ``tipos`` do formulario (#207)."""
    do_script: dict[tuple[str, str], set[str]] = {}
    for area, instancia, codigo in _tipos_do_script_tjgo():
        do_script.setdefault((instancia, area), set()).add(codigo)
    assert do_script == ORGAOS_POR_INSTANCIA_E_AREA


@pytest.mark.parametrize(
    "filtros",
    [
        {"id_instancia": 151, "id_area": 1},
        {"id_instancia": "151", "id_area": "2", "id_serventia_subtipo": "6"},
        {"id_instancia": 15, "id_serventia_subtipo": 66},
        {"id_instancia": 151, "id_serventia_subtipo": 14},
        # Orgaos do 1o grau so aparecem com "Todas as instancias".
        {"id_instancia": 15, "id_serventia_subtipo": 27},
        {"id_instancia": 0, "id_area": 1, "id_serventia_subtipo": 20},
        {"id_instancia": 0, "id_area": 2, "id_serventia_subtipo": 6},
    ],
)
def test_tjgo_recusa_combinacao_que_o_formulario_nao_monta(filtros):
    with pytest.raises(ValidationError, match="formulário do Projudi"):
        InputCJSGTJGO(pesquisa="x", **filtros)


@pytest.mark.parametrize(
    "filtros",
    [
        {"id_instancia": 151, "id_serventia_subtipo": 6},
        {"id_instancia": 15, "id_area": 1, "id_serventia_subtipo": 22},
        {"id_instancia": 15, "id_area": 2, "id_serventia_subtipo": "22"},
        {"id_instancia": 0, "id_serventia_subtipo": 27},
        {"id_instancia": 0, "id_area": 2, "id_serventia_subtipo": 42},
        {"id_instancia": 0, "id_area": 1},
    ],
)
def test_tjgo_aceita_combinacao_que_o_formulario_monta(filtros):
    InputCJSGTJGO(pesquisa="x", **filtros)


def test_tjgo_output_accepts_parser_shape():
    """OutputCJSGTJGO aceita o shape real do parser (a ementa em ``ementa`` e em ``texto``)."""
    row: dict[str, Any] = {
        "processo": "0000000-00.2024.8.09.0001",
        "id_arquivo": "abc",
        "orgao_julgador": "1a Vara",
        "relator": "Fulano",
        "data_julgamento": date(2024, 1, 15),
        "texto": "EMENTA: ...",
        "ementa": "EMENTA: ...",
    }
    model = OutputCJSGTJGO(**row)
    assert model.processo == row["processo"]
    assert model.ementa == model.texto
