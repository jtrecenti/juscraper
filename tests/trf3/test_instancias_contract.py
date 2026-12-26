"""As duas instâncias do ``cjsg`` do TRF3: uma busca na aba do tribunal e outra na das Turmas Recursais (#1457)."""
from __future__ import annotations

from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.courts.trf3.cjsg_download import INDEX_URL, _opcoes_orgao
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3
from juscraper.schemas.cjsg import instancia_do_orgao
from tests._helpers import gravar_instancia_como_a_0_7_0, gravar_meta_da_retomada, load_sample, meta_da_retomada
from tests.trf3._cjsg_contract import SEMESTRE, _semestre
from tests.trf3._cjsg_mock import add_search

_DAS_DUAS: dict[str, Any] = {**SEMESTRE, "turmas_recursais": True}
_TRIBUNAL = ("acordaos", "results_normal_page_01.html")
_TURMAS = ("turmas_recursais", "turmas_recursais_page_01.html")


def _portal(*buscas: tuple[str, str]) -> None:
    for base, sample in buscas:
        add_search(_semestre("medicamento", base), sample, base=base)


@responses.activate(registry=OrderedRegistry)
def test_padrao_busca_no_tribunal_e_depois_nas_turmas(mocker):
    mocker.patch("time.sleep")
    _portal(_TRIBUNAL, _TURMAS)

    df = jus.scraper("trf3").cjsg("medicamento", paginas=1, **_DAS_DUAS)

    assert df["instancia"].tolist() == ["segundo_grau"] * 10 + ["turma_recursal"] * 10
    assert df["base"].tolist() == ["acordaos"] * 10 + ["turmas_recursais"] * 10
    assert len(responses.calls) == 6


@responses.activate(registry=OrderedRegistry)
def test_monocraticas_tambem_saem_das_duas(mocker):
    mocker.patch("time.sleep")
    _portal(
        ("monocraticas", "monocraticas_page_01.html"),
        ("monocraticas_turmas_recursais", "monocraticas_turmas_recursais_page_01.html"),
    )

    df = jus.scraper("trf3").cjsg("medicamento", paginas=1, base="monocraticas", **_DAS_DUAS)

    assert df["instancia"].drop_duplicates().tolist() == ["segundo_grau", "turma_recursal"]


@responses.activate(registry=OrderedRegistry)
def test_falha_nas_turmas_guarda_o_tribunal_e_a_pasta_continua_dali(mocker, tmp_path):
    mocker.patch("time.sleep")
    _portal(_TRIBUNAL)
    responses.add(responses.GET, INDEX_URL.format(indice=1), status=404)
    trf3 = jus.scraper("trf3")

    with pytest.raises(ColetaParcialError, match="parou na busca turma_recursal") as erro:
        trf3.cjsg("medicamento", paginas=1, retomada=tmp_path, **_DAS_DUAS)
    assert set(erro.value.resultado["instancia"]) == {"segundo_grau"}
    responses.reset()
    _portal(_TURMAS)
    df = trf3.cjsg("medicamento", paginas=1, retomada=tmp_path, **_DAS_DUAS)

    assert len(responses.calls) == 3
    assert df["instancia"].tolist() == ["segundo_grau"] * 10 + ["turma_recursal"] * 10


@pytest.mark.parametrize(
    ("antiga", "nova"),
    [
        ("turmas_recursais", {"base": "acordaos", "segundo_grau": False}),
        ("monocraticas_turmas_recursais", {"base": "monocraticas", "segundo_grau": False}),
    ],
)
def test_base_antiga_ainda_vale_com_aviso(antiga, nova):
    with pytest.warns(DeprecationWarning, match=f"use segundo_grau=False com base='{nova['base']}'"):
        inp = InputCJSGTRF3.model_validate({"pesquisa": "x", "base": antiga})

    assert inp.model_dump() == InputCJSGTRF3.model_validate({"pesquisa": "x", **nova}).model_dump()
    assert inp.base_do_portal == antiga
    with pytest.raises(ValidationError, match=r"base é o nome antigo de .* não combina com turmas_recursais"):
        InputCJSGTRF3.model_validate({"pesquisa": "x", "base": antiga, "turmas_recursais": True})


@pytest.mark.parametrize(("aba", "instancia"), [("acordaos", "segundo_grau"), ("turmas_recursais", "turma_recursal")])
def test_cada_orgao_do_formulario_leva_a_busca_a_instancia_dele(aba, instancia):
    """Os 54 órgãos das duas abas, pelo rótulo e pelo nome indexado."""
    opcoes = _opcoes_orgao(load_sample("trf3", f"cjsg/index_{aba}.html"))
    assert opcoes

    for nome in {nome for opcao in opcoes for nome in opcao}:
        assert instancia_do_orgao(nome) == instancia, nome
        assert InputCJSGTRF3(pesquisa="x", orgao_julgador=nome).instancias == (instancia,), nome


@pytest.mark.parametrize("filtro", [{"numero_classe": "1708075"}, {"legislacao": "LEI-8080"}])
def test_filtro_so_do_tribunal_deixa_as_turmas_de_fora_com_aviso(filtro):
    nome = next(iter(filtro))
    with pytest.warns(UserWarning, match=f"as Turmas Recursais não têm o filtro {nome}, e a busca as deixa de fora"):
        inp = InputCJSGTRF3.model_validate({"pesquisa": "x", **filtro})
    assert inp.instancias == ("segundo_grau",)

    with pytest.raises(ValidationError, match=f"a busca das Turmas Recursais não aceita o.* filtro.* {nome}"):
        InputCJSGTRF3.model_validate({"pesquisa": "x", "segundo_grau": False, **filtro})


@pytest.mark.parametrize(
    ("busca", "antiga", "filtros"),
    [(_TRIBUNAL, "acordaos", {"turmas_recursais": False}), (_TURMAS, "turmas_recursais", {"segundo_grau": False})],
)
@responses.activate(registry=OrderedRegistry)
def test_pasta_da_0_7_0_continua_a_mesma_base_e_recusa_as_duas(mocker, tmp_path, busca, antiga, filtros):
    mocker.patch("time.sleep")
    _portal(busca)
    trf3 = jus.scraper("trf3")
    pedido = {"pesquisa": "medicamento", "paginas": 1, "retomada": tmp_path, **SEMESTRE}
    del pedido["turmas_recursais"]
    antes = trf3.cjsg(**pedido, **filtros)
    identidade = meta_da_retomada(tmp_path, "identidade")
    assert identidade["busca"].pop("base") == "acordaos"
    gravar_meta_da_retomada(tmp_path, "identidade", identidade)
    gravar_instancia_como_a_0_7_0(tmp_path, nome="base", valor=antiga)

    pd.testing.assert_frame_equal(trf3.cjsg(**pedido, **filtros), antes)
    assert len(responses.calls) == 3
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem"):
        trf3.cjsg(**pedido)
