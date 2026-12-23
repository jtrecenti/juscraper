"""O ``*_download`` do STM com ``retomada=``: grava a pasta e devolve o caminho dela.

A mesma busca, repetida com a mesma pasta pelo método completo, volta da
pasta sem pedido.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from tests.stm._processos_contract import AER_FISICO, _add_aer
from tests.stm._sessoes_contract import _add_sessoes, _json

pytestmark = pytest.mark.usefixtures("pausas")


@responses.activate
def test_listar_processos_download_com_retomada_grava_a_pasta(tmp_path):
    _add_aer(1)
    stm = jus.scraper("stm", sleep_time=0)

    pasta = stm.listar_processos_download(**AER_FISICO, paginas=1, retomada=tmp_path)
    assert pasta == str(tmp_path)
    responses.reset()
    df = stm.listar_processos(**AER_FISICO, paginas=1, retomada=tmp_path)

    assert len(responses.calls) == 0
    assert len(df) == 200
    assert df.equals(stm.listar_processos_parse(pasta))


@responses.activate
def test_listar_sessoes_download_com_retomada_grava_a_pasta(tmp_path):
    _add_sessoes(1, _json("sessoes/primeiro_trimestre_2024.json"))
    stm = jus.scraper("stm", sleep_time=0)

    pasta = stm.listar_sessoes_download(retomada=tmp_path)
    assert pasta == str(tmp_path)
    responses.reset()
    df = stm.listar_sessoes(retomada=tmp_path)

    assert len(responses.calls) == 0
    assert len(df) == len(_json("sessoes/primeiro_trimestre_2024.json")["data"])
    assert df.equals(stm.listar_sessoes_parse(pasta))
