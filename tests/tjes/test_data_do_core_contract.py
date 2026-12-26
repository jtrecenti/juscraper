"""TJES: a data que o portal filtra em cada core, a da juntada no PJe e a do julgamento nas bases antigas."""
from __future__ import annotations

import warnings
from typing import Any

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.common.identidade import atualizar_busca_gravada, identidade_da_busca, renomear_campos
from tests._helpers import load_sample, params_enviados
from tests.tjes._cjsg_contract import BASE

DATAS = {"inicio": "01/03/2014", "fim": "31/03/2014"}
JUNTADA: dict[str, Any] = {f"data_juntada_{ponta}": dia for ponta, dia in DATAS.items()}
JULGAMENTO: dict[str, Any] = {f"data_julgamento_{ponta}": dia for ponta, dia in DATAS.items()}
DO_PJE = [("cjsg", {}), ("cjsg", {"core": "pje2g_mono"}), ("cjpg", {})]
LEGADOS = ["legado", "turma_recursal_legado"]


def _datas_enviadas(metodo: str, **filtros: Any) -> tuple[Any, Any]:
    responses.add(responses.GET, BASE, body=load_sample("tjes", f"{metodo}/no_results.json"))
    getattr(jus.scraper("tjes"), metodo)("dano moral", paginas=1, **filtros)
    params = params_enviados(responses.calls[-1].request)
    return params.get("dataIni"), params.get("dataFim")


@pytest.mark.parametrize(("metodo", "filtros"), DO_PJE)
@responses.activate
def test_no_pje_o_nome_antigo_faz_a_mesma_busca_com_aviso(metodo, filtros):
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        novo = _datas_enviadas(metodo, **filtros, **JUNTADA)
    aviso = rf"data_julgamento_\* está deprecado no {metodo}.*use data_juntada_\*"
    with pytest.warns(DeprecationWarning, match=aviso):
        antigo = _datas_enviadas(metodo, **filtros, **JULGAMENTO)

    assert antigo == novo == ("2014-03-01", "2014-03-31")


@pytest.mark.parametrize(("metodo", "filtros"), DO_PJE)
@responses.activate
def test_no_pje_o_nome_antigo_junto_do_novo_e_recusado(metodo, filtros):
    datas = {"data_julgamento_inicio": "01/03/2014", "data_juntada_fim": "31/03/2014"}
    with pytest.raises(ValueError, match="nome antigo"):
        getattr(jus.scraper("tjes"), metodo)("x", **filtros, **datas)

    assert not responses.calls


@pytest.mark.parametrize("core", LEGADOS)
@responses.activate
def test_nos_legados_a_data_e_a_do_julgamento_sem_aviso(core):
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert _datas_enviadas("cjsg", core=core, **JULGAMENTO) == ("2014-03-01", "2014-03-31")


@pytest.mark.parametrize("core", LEGADOS)
@responses.activate
def test_nos_legados_a_data_da_juntada_e_recusada(core):
    with pytest.raises(ValidationError, match=r"data_juntada_\* não vale no core .*só filtra data_julgamento_\*"):
        jus.scraper("tjes").cjsg("x", core=core, **JUNTADA)

    assert not responses.calls


@pytest.mark.parametrize("com_data", [True, False])
@pytest.mark.parametrize(
    ("metodo", "filtros", "datas"),
    [*((metodo, filtros, JUNTADA) for metodo, filtros in DO_PJE),
     *(("cjsg", {"core": core}, JULGAMENTO) for core in LEGADOS)],
)
def test_pasta_gravada_so_com_data_julgamento_e_a_mesma_busca(metodo, filtros, datas, com_data):
    schema = getattr(jus.scraper("tjes"), f"INPUT_{metodo.upper()}")
    inp = schema(pesquisa="x", **filtros, **(datas if com_data else {}))
    atual = identidade_da_busca(inp, tribunal="TJES", metodo=metodo)
    # Antes, a pasta só tinha ``data_julgamento_*``, com a data que ia ao portal.
    antiga = {campo: valor for campo, valor in atual["busca"].items() if not campo.startswith("data_")}
    antiga |= {nome: datas[nova] if com_data else None for nome, nova in zip(JULGAMENTO, datas, strict=True)}
    gravada = {**atual, "busca": antiga}

    assert gravada != atual
    assert atualizar_busca_gravada(gravada) == atual
    fim = next(nome for nome in datas if nome.endswith("_fim"))
    assert renomear_campos(gravada, {"data_julgamento_fim": "2014-03-31"}) == {fim: "2014-03-31"}


def test_jus_cjsg_recusa_o_tjes_com_data_de_julgamento():
    with responses.RequestsMock() as rsps, pytest.raises(ValueError, match=r"- TJES: .*[\s\S]*só filtra data_juntada_"):
        jus.cjsg(["tjsp", "tjes"], "dano", **JULGAMENTO)

    assert not rsps.calls


@pytest.mark.parametrize("core", ["pje2g", *LEGADOS])
def test_data_da_publicacao_e_recusada_sem_sugerir_outra_data(core):
    with pytest.raises(TypeError, match="data_publicacao_inicio") as erro:
        jus.scraper("tjes").cjsg("x", core=core, data_publicacao_inicio="01/03/2014")

    assert "quis dizer" not in str(erro.value)
