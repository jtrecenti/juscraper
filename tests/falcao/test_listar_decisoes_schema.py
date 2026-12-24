"""Regras entre campos do schema ``InputListarDecisoesFalcao``.

A recusa pelo método público, sem rede, fica em ``test_falcao_contract.py`` e
``test_falcao_checkpoint_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.aggregators.falcao.schemas import InputListarDecisoesFalcao


def test_retomada_e_campo_do_schema(tmp_path):
    assert InputListarDecisoesFalcao(pesquisa="dano moral", retomada=tmp_path).retomada == tmp_path


@pytest.mark.parametrize("antigo", ["checkpoint_dir", "resume"])
def test_nomes_antigos_nao_sao_campos_do_schema(antigo):
    """O client os resolve antes do schema (``resolver_checkpoint_deprecado``)."""
    with pytest.raises(ValidationError, match=antigo):
        InputListarDecisoesFalcao.model_validate({"pesquisa": "dano moral", antigo: True})


def test_fim_sozinho_antes_do_piso_e_recusado():
    with pytest.raises(ValidationError, match=r"'data_juntada_fim' \(1899-12-31\) é anterior a 1900-01-01"):
        InputListarDecisoesFalcao(pesquisa="dano moral", data_juntada_fim="1899-12-31")


@pytest.mark.parametrize(
    "datas",
    [
        {"data_juntada_fim": "1900-01-01"},
        {"data_juntada_inicio": "1850-01-01", "data_juntada_fim": "1899-12-31"},
    ],
    ids=["fim-no-piso", "fim-antigo-com-inicio"],
)
def test_fim_no_piso_ou_com_inicio_passa(datas):
    InputListarDecisoesFalcao(pesquisa="dano moral", **datas)


_FILTROS_CSV = ["tribunais", "relator", "orgao_julgador", "classe", "fase_processual", "prioridade"]


@pytest.mark.parametrize("campo", _FILTROS_CSV)
@pytest.mark.parametrize("valor", [["", "TRT1"], ["TRT1", " "], ["TRT1", None], ",TRT1", "TRT1,,TRT2", ["TRT1,"]])
def test_filtro_csv_recusa_valor_vazio(campo, valor):
    """Antes, ``tribunais=["", "TRT1"]`` ia ao backend como ``",TRT1"``."""
    with pytest.raises(ValidationError, match=f"{campo} não aceita (item|valor) vazio"):
        InputListarDecisoesFalcao(pesquisa="x", **{campo: valor})


@pytest.mark.parametrize("campo", _FILTROS_CSV)
@pytest.mark.parametrize("valor", ["", " ", []])
def test_filtro_csv_em_branco_e_sem_filtro(campo, valor):
    assert getattr(InputListarDecisoesFalcao(pesquisa="x", **{campo: valor}), campo) is None
