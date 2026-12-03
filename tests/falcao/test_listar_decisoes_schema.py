"""Regras entre campos do schema ``InputListarDecisoesFalcao``.

A recusa pelo método público, sem rede, fica em ``test_falcao_contract.py`` e
``test_falcao_checkpoint_contract.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.aggregators.falcao.schemas import InputListarDecisoesFalcao


def test_resume_sem_checkpoint_dir_e_recusado():
    with pytest.raises(ValidationError, match=r"resume=True exige checkpoint_dir\."):
        InputListarDecisoesFalcao(pesquisa="dano moral", resume=True)


def test_resume_com_checkpoint_dir_passa(tmp_path):
    assert InputListarDecisoesFalcao(pesquisa="dano moral", resume=True, checkpoint_dir=tmp_path).resume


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
