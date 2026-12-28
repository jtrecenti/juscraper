"""``listar_processos(numero_processo=...)`` avisa dos números que o DataJud não trouxe (#1573)."""
from __future__ import annotations

import warnings
from typing import Any

import pytest

import juscraper as jus
from juscraper.aggregators.datajud import client as datajud_client
from juscraper.aggregators.datajud.exceptions import NumerosNaoEncontradosWarning
from juscraper.common.cnj import clean_cnj

pytestmark = pytest.mark.usefixtures("pausas")

CNJ_TJSP = "1000413-22.2017.8.26.0415"
CNJ_TJMG = "1000413-22.2017.8.13.0415"
CNJ_MINAS = "0001234-56.2015.4.01.3800"


def _indices(mocker, processos: dict[str, list[str]]):
    """O DataJud de mentira: cada alias devolve, dos números pedidos, os que ``processos`` diz que ele tem."""
    def buscar(*, scraper: Any, alias: str, query_payload: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
        pedidos = query_payload["query"]["bool"]["must"][0]["terms"]["numeroProcesso"]
        achados = [n for n in map(clean_cnj, processos.get(alias, [])) if n in pedidos]
        hits = [{"_source": {"numeroProcesso": n}, "sort": [n]} for n in achados]
        return {"hits": {"total": {"value": len(hits), "relation": "eq"}, "hits": hits}}

    return mocker.patch.object(datajud_client, "call_datajud_api", side_effect=buscar)


def _avisos(**filtros: Any) -> list[str]:
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("datajud").listar_processos(**filtros)
    assert all(a.category is NumerosNaoEncontradosWarning and a.filename == __file__ for a in avisos)
    return [str(a.message) for a in avisos]


def test_avisa_quantos_e_quais_faltam_sem_pedido_a_mais(mocker):
    buscas = _indices(mocker, {"api_publica_tjsp": [CNJ_TJSP]})
    (aviso,) = _avisos(numero_processo=[CNJ_TJSP, CNJ_TJMG, clean_cnj(CNJ_TJMG)])
    assert f"1 de 2 número(s) de processo não vieram: {CNJ_TJMG}. " in aviso
    assert buscas.call_count == 2


def test_numero_solto_que_nao_veio_avisa(mocker):
    _indices(mocker, {})
    (aviso,) = _avisos(numero_processo=CNJ_TJSP)
    assert f"1 de 1 número(s) de processo não vieram: {CNJ_TJSP}. " in aviso


def test_lista_grande_mostra_so_os_primeiros(mocker):
    _indices(mocker, {})
    numeros = [f"{n:07d}-22.2017.8.26.0415" for n in range(1, 13)]
    (aviso,) = _avisos(numero_processo=numeros)
    assert aviso.startswith("DataJud: 12 de 12 ")
    assert f"{numeros[9]} e mais 2. " in aviso
    assert numeros[10] not in aviso


@pytest.mark.parametrize("alias", ["api_publica_trf1", "api_publica_trf6"])
def test_processo_de_minas_em_um_dos_dois_indices_nao_falta(mocker, alias):
    _indices(mocker, {alias: [CNJ_MINAS]})
    assert _avisos(numero_processo=[CNJ_MINAS]) == []


def test_processo_de_minas_em_nenhum_dos_indices_falta_uma_vez(mocker):
    _indices(mocker, {})
    (aviso,) = _avisos(numero_processo=[CNJ_MINAS])
    assert f"1 de 1 número(s) de processo não vieram: {CNJ_MINAS}. " in aviso


def test_com_paginas_nao_avisa(mocker):
    _indices(mocker, {})
    assert _avisos(numero_processo=[CNJ_TJSP], paginas=1) == []


def test_busca_sem_numero_nao_avisa(mocker):
    mocker.patch.object(
        datajud_client, "call_datajud_api",
        return_value={"hits": {"total": {"value": 0, "relation": "eq"}, "hits": []}},
    )
    assert _avisos(tribunal="TJSP") == []


def test_retomada_avisa_pela_pasta_inteira(mocker, tmp_path):
    """A pasta já completa não faz pedido, e o aviso sai do mesmo jeito."""
    buscas = _indices(mocker, {"api_publica_tjsp": [CNJ_TJSP]})
    filtros = {"numero_processo": [CNJ_TJSP, CNJ_TJMG], "retomada": tmp_path / "coleta"}
    primeira = _avisos(**filtros)
    pedidos = buscas.call_count
    assert _avisos(**filtros) == primeira
    assert len(primeira) == 1
    assert buscas.call_count == pedidos
