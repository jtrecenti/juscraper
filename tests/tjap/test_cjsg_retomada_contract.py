"""Contrato da ``retomada=`` no cjsg do TJAP.

A API não publica o total: a busca acaba na primeira página curta, e uma
página curta já gravada encerra a retomada sem nova requisição.
"""
import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from tests._helpers import corpo_json_enviado, load_sample

BASE = "https://tucujuris.tjap.jus.br/api/publico/consultar-jurisprudencia"
PESQUISA = "dano moral"


def _payload(pesquisa: str, offset: int) -> dict:
    payload: dict[str, object] = {"orgao": "0", "ementa": pesquisa, "votacao": "0", "tipo_jurisprudencia": None}
    if offset > 0:
        payload["offset"] = offset
    return payload


def _add_page(offset: int, sample: str | None = None, *, status: int = 200, pesquisa: str = PESQUISA) -> None:
    responses.add(
        responses.POST,
        BASE,
        body="" if sample is None else load_sample("tjap", sample),
        status=status,
        content_type="application/json",
        match=[json_params_matcher(_payload(pesquisa, offset))],
    )


def _offsets_pedidos() -> list[int]:
    return [corpo_json_enviado(call.request).get("offset", 0) for call in responses.calls]


def _add_tres_paginas(*, falha_na_terceira: bool = False) -> None:
    _add_page(0, "cjsg/results_normal_page_01.json")
    _add_page(20, "cjsg/results_normal_page_02.json")
    if falha_na_terceira:
        _add_page(40, status=500)
    else:
        _add_page(40, "cjsg/single_page.json")


@responses.activate
def test_cjsg_interrompido_retoma_sem_repetir(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjap = jus.scraper("tjap")
    _add_tres_paginas()
    sem_retomada = tjap.cjsg(PESQUISA)
    responses.reset()

    pasta = tmp_path / "coleta"
    _add_tres_paginas(falha_na_terceira=True)
    with pytest.raises(ColetaParcialError) as erro:
        tjap.cjsg(PESQUISA, retomada=pasta)
    assert len(erro.value.resultado) == 40
    responses.reset()

    _add_tres_paginas()
    df = tjap.cjsg(PESQUISA, retomada=pasta)

    assert _offsets_pedidos() == [40]
    pd.testing.assert_frame_equal(df, sem_retomada)
    responses.reset()

    # Concluída, a mesma chamada lê a pasta: a página curta gravada encerra a busca.
    pd.testing.assert_frame_equal(tjap.cjsg(PESQUISA, retomada=pasta), sem_retomada)
    assert len(responses.calls) == 0


@responses.activate
def test_cjsg_com_outra_busca_recusa_a_pasta_antes_de_requisitar(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjap = jus.scraper("tjap")
    _add_page(0, "cjsg/single_page.json")
    tjap.cjsg(PESQUISA, retomada=tmp_path / "coleta")
    n_chamadas = len(responses.calls)

    with pytest.raises(PastaRecusadaError, match="pesquisa"):
        tjap.cjsg("outra busca", retomada=tmp_path / "coleta")
    assert len(responses.calls) == n_chamadas


@responses.activate
def test_cjsg_com_paginas_fora_de_ordem_le_a_pasta_na_ordem_pedida(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjap = jus.scraper("tjap")
    for _ in range(2):
        _add_page(20, "cjsg/results_normal_page_02.json")
        _add_page(0, "cjsg/results_normal_page_01.json")
    sem_retomada = tjap.cjsg(PESQUISA, paginas=[2, 1])

    pd.testing.assert_frame_equal(tjap.cjsg(PESQUISA, paginas=[2, 1], retomada=tmp_path / "coleta"), sem_retomada)
