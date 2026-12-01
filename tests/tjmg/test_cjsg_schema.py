"""Regras do schema ``InputCJSGTJMG`` que valem so para o TJMG."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjmg.schemas import InputCJSGTJMG


@pytest.mark.parametrize(
    "datas",
    [{}, {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "31/01/2025"}],
    ids=["sem-data", "com-data"],
)
@pytest.mark.parametrize("pesquisa", ["", "   "], ids=["vazia", "espacos"])
def test_tjmg_exige_palavras(pesquisa, datas):
    """Sem palavras, o formulário recusa a busca, também com a data de julgamento (01/12/2026)."""
    with pytest.raises(ValidationError, match="TJMG cjsg: informe pesquisa"):
        InputCJSGTJMG(pesquisa=pesquisa, **datas)


def test_tjmg_aceita_palavras():
    assert InputCJSGTJMG(pesquisa="dano moral").pesquisa == "dano moral"
