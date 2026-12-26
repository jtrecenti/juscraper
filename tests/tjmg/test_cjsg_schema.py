"""Regras do schema ``InputCJSGTJMG`` que valem so para o TJMG."""
from __future__ import annotations

import warnings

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
    with pytest.raises(ValidationError, match="TJMG cjsg: informe ao menos um de: pesquisa, orgao_julgador, relator"):
        InputCJSGTJMG(pesquisa=pesquisa, **datas)


def test_tjmg_aceita_palavras():
    assert InputCJSGTJMG(pesquisa="dano moral").pesquisa == "dano moral"


@pytest.mark.parametrize("filtro", ["orgao_julgador", "relator"])
def test_tjmg_orgao_ou_relator_bastam_sem_palavras(filtro):
    """Com o órgão julgador ou o relator, o formulário lista a busca sem palavras (18/12/2026)."""
    assert InputCJSGTJMG.model_validate({"pesquisa": "", filtro: "Fulano"}).model_dump()[filtro] == ["Fulano"]


@pytest.mark.parametrize("filtro", ["classe", "assunto"])
def test_tjmg_classe_e_assunto_nao_bastam_sem_palavras(filtro):
    with pytest.raises(ValidationError, match="informe ao menos um de"):
        InputCJSGTJMG.model_validate({"pesquisa": "", filtro: "Apelação Cível"})


def test_tjmg_nome_em_branco_vale_como_filtro_ausente():
    """O nome solto em branco e a lista vazia não contam como critério nem vão ao formulário."""
    inp = InputCJSGTJMG.model_validate({"pesquisa": "x", "relator": "  ", "classe": "", "assunto": []})
    assert (inp.relator, inp.classe, inp.assunto) == (None, None, None)
    with pytest.raises(ValidationError, match="informe ao menos um de"):
        InputCJSGTJMG.model_validate({"pesquisa": "", "relator": ""})


def test_tjmg_sem_base_avisa_que_as_turmas_recursais_ficam_de_fora():
    """As turmas ficam em buscas com outros filtros; quem escolhe a base já sabe disso, e não recebe o aviso (#1457)."""
    with pytest.warns(UserWarning, match='só os acórdãos do tribunal. .*base="turmas_recursais".*base="acordaos"'):
        InputCJSGTJMG(pesquisa="dano moral")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        InputCJSGTJMG(pesquisa="dano moral", base="acordaos")
        InputCJSGTJMG(pesquisa="dano moral", base="turmas_recursais_pje")
