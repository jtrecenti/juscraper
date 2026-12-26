"""As instâncias do ``cjsg`` do TJPA, que vão juntas no campo ``origem`` de uma busca só (#1457)."""
from __future__ import annotations

import json

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.tjpa.download import BASE_URL
from juscraper.courts.tjpa.schemas import ORIGENS, InputCJSGTJPA
from tests._helpers import corpo_json_enviado, load_sample

_TRIBUNAL, _TURMAS = ORIGENS


def _origem_enviada(**filtros) -> list[str]:
    """O ``origem`` do único pedido da busca."""
    responses.add(responses.POST, BASE_URL, body=load_sample("tjpa", "cjsg/no_results.json"))
    jus.scraper("tjpa").cjsg("dano moral", paginas=1, **filtros)
    (chamada,) = responses.calls
    origem: list[str] = corpo_json_enviado(chamada.request)["origem"]
    return origem


@pytest.mark.parametrize(
    ("filtros", "origens"),
    [
        ({}, [_TRIBUNAL, _TURMAS]),
        ({"turmas_recursais": False}, [_TRIBUNAL]),
        ({"segundo_grau": False}, [_TURMAS]),
    ],
)
@responses.activate
def test_as_instancias_pedidas_vao_na_mesma_busca(filtros, origens):
    assert _origem_enviada(**filtros) == origens


@pytest.mark.parametrize(
    ("origem", "novo", "origens"),
    [
        ("tribunal de justica do estado do para", "turmas_recursais=False", [_TRIBUNAL]),
        (["Turmas Recursais dos Juizados Especiais"], "segundo_grau=False", [_TURMAS]),
        ([_TRIBUNAL, _TURMAS], "", [_TRIBUNAL, _TURMAS]),
    ],
)
@responses.activate
def test_origem_deprecado_faz_a_mesma_busca_com_aviso(origem, novo, origens):
    with pytest.warns(DeprecationWarning, match=f"origem=.* está deprecado e sai na 0.9.0.*{novo}"):
        enviadas = _origem_enviada(origem=origem)

    assert enviadas == origens


@pytest.mark.parametrize("instancia", [{"segundo_grau": True}, {"turmas_recursais": False}])
def test_origem_nao_combina_com_os_parametros_novos(instancia):
    with pytest.raises(ValidationError, match=next(iter(instancia))):
        InputCJSGTJPA(pesquisa="dano moral", origem=[_TRIBUNAL], **instancia)


def test_coluna_instancia_vem_da_origem_da_linha():
    df = jus.scraper("tjpa").cjsg_parse([json.loads(load_sample("tjpa", "cjsg/dia_1970_julgamento_texto.json"))])

    esperada = {"Tribunal de Justiça do Estado do Pará": "segundo_grau",
                "Turmas Recursais dos Juizados Especiais": "turma_recursal"}
    assert set(df["origem"]) == set(esperada)
    assert df["instancia"].tolist() == df["origem"].map(esperada).tolist()
