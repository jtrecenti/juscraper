"""As duas instâncias do ``cjsg`` do TJGO, pelo seletor "Instância" do formulário, e a coluna ``instancia`` (#1457)."""
from __future__ import annotations

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.tjgo.schemas import InputCJSGTJGO
from tests._helpers import load_sample
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES, formularios, responder

PAGINA_1 = "results_normal_page_01.html"


@pytest.mark.parametrize(
    ("filtros", "codigo"), [({}, "0"), ({"turmas_recursais": False}, "15"), ({"segundo_grau": False}, "151")]
)
@responses.activate
@pytest.mark.usefixtures("pausas", "tokens")
def test_cada_escolha_custa_uma_busca(filtros, codigo):
    responder(PAGINA_1)

    jus.scraper("tjgo").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **filtros)

    assert [formulario["Id_Instancia"] for formulario in formularios()] == [codigo]


@pytest.mark.parametrize(
    ("antigo", "codigo", "conselho"),
    [
        ("0", "0", "tire-o da chamada"),
        (15, "15", "use turmas_recursais=False"),
        ("151", "151", "use segundo_grau=False"),
    ],
)
def test_id_instancia_ainda_vale_com_aviso(antigo, codigo, conselho):
    with pytest.warns(DeprecationWarning, match=f"id_instancia='{codigo}' está deprecado .* {conselho}"):
        inp = InputCJSGTJGO.model_validate({"pesquisa": "x", "id_instancia": antigo})

    assert inp.codigo_da_instancia == codigo


def test_id_instancia_nao_combina_com_o_nome_novo():
    with pytest.raises(ValidationError, match=r"id_instancia é o nome antigo de .* não combina com segundo_grau"):
        InputCJSGTJGO(pesquisa="x", id_instancia="15", segundo_grau=True)


@pytest.mark.parametrize(
    ("orgao", "instancia"),
    [
        ("5ª Câmara Cível", "segundo_grau"),
        ("Turma de Uniformização", "turma_recursal"),
        ("Goiânia - 3ª Vara Cível", None),
        ("Anápolis - 1º Juizado Especial Cível", None),
        ("UPJ dos Juizados Especiais Cíveis", None),
        ("UPJ Fazenda Pública Estadual", None),
        ("UPJ Turma Recursal", "turma_recursal"),
        ("Plantão 2º Grau - Órgão Especial", "segundo_grau"),
        ("Conselho Superior de Magistratura", "segundo_grau"),
    ],
)
def test_coluna_instancia_sai_do_nome_do_orgao(orgao, instancia):
    """Sample real, com o órgão de algumas decisões trocado: o que o portal tem do 1º grau sai sem instância."""
    tjgo = jus.scraper("tjgo")
    html = load_sample("tjgo", f"cjsg/{PAGINA_1}", encoding="latin-1")
    assert tjgo.cjsg_parse([html])["instancia"].iloc[0] == "turma_recursal"

    df = tjgo.cjsg_parse([html.replace("2ª Turma Recursal dos Juizados Especiais", orgao)])

    assert df["orgao_julgador"].iloc[0] == orgao
    assert df["instancia"].iloc[0] == instancia
