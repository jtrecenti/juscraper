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
