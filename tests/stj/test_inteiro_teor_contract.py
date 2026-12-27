"""Contratos do inteiro teor do STJ em PDF (``baixar_acordao`` e ``baixar_acordaos``)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
import pytest
import responses

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.stj.inteiro_teor import (
    AcordaoIndisponivelError,
    AcordaoInvalidoError,
    AcordaoNaoEncontradoError,
)
from tests._helpers import load_sample_bytes, relogio_do_intervalo
from tests.stj._portal import raspador, registrar_pdf

REGISTRO, PUBLICACAO = "201902820898", dt.date(2020, 11, 12)
NAO_ENCONTRADO = load_sample_bytes("stj", "inteiro_teor/nao_encontrado.txt")


@pytest.mark.parametrize("data", [PUBLICACAO, "12/11/2020", "2020-11-12", pd.Timestamp(PUBLICACAO)])
@responses.activate
def test_pdf_gravado_e_nao_pedido_de_novo(tmp_path, data):
    registrar_pdf()
    stj = raspador(tmp_path / "cache")

    caminho = stj.baixar_acordao(REGISTRO, data, tmp_path)

    assert Path(caminho) == tmp_path / "acordaos" / "201902820898_20201112.pdf"
    assert Path(caminho).read_bytes() == load_sample_bytes("stj", "inteiro_teor/acordao.pdf")
    assert str(responses.calls[0].request.url).endswith("?num_registro=201902820898&dt_publicacao=12%2F11%2F2020")
    assert stj.baixar_acordao(REGISTRO, data, tmp_path) == caminho
    assert len(responses.calls) == 1


@pytest.mark.parametrize(("registro", "data"), [("123", PUBLICACAO), (None, PUBLICACAO), (REGISTRO, None),
                                                (REGISTRO, "ontem"), (REGISTRO, pd.NaT)])
def test_entrada_invalida_nao_faz_pedido(tmp_path, registro, data):
    with pytest.raises(AcordaoInvalidoError, match="numero_registro"):
        raspador(tmp_path).baixar_acordao(registro, data)


@pytest.mark.parametrize(
    ("resposta", "erro"),
    [
        ({"body": NAO_ENCONTRADO}, AcordaoNaoEncontradoError),
        ({"body": b"<html><title>Manutencao</title></html>"}, AcordaoIndisponivelError),
        ({"body": b"desafio", "status": 403, "headers": {"cf-mitigated": "challenge"}}, BotChallengeBlockedError),
    ],
)
@responses.activate
def test_resposta_sem_pdf_levanta_e_nao_grava(tmp_path, resposta, erro):
    registrar_pdf(**resposta)
    with pytest.raises(erro):
        raspador(tmp_path).baixar_acordao(REGISTRO, PUBLICACAO, tmp_path)
    assert not list(tmp_path.rglob("*.pdf"))
    assert len(responses.calls) == 1


@responses.activate
def test_lote_com_falhas_e_pausa_entre_pedidos(tmp_path, mocker):
    pausas = relogio_do_intervalo(mocker)
    registrar_pdf()
    registrar_pdf(body=NAO_ENCONTRADO)
    decisoes = pd.DataFrame({
        "processo": ["REsp 1", "REsp 2", "REsp 3"],
        "numero_registro": [REGISTRO, "202000265964", REGISTRO],
        "data_publicacao": [PUBLICACAO, dt.date(2022, 5, 6), None],
    })
    stj = raspador(tmp_path / "cache")
    stj.sleep_time = 1.5

    with pytest.warns(UserWarning, match="REsp 2: nao_encontrado"):
        saida = stj.baixar_acordaos(decisoes, tmp_path)

    assert list(saida.motivo_falha) == [None, "nao_encontrado", "entrada_invalida"]
    assert [bool(caminho) for caminho in saida.caminho_acordao] == [True, False, False]
    assert pausas == [1.5]


@responses.activate
def test_retomada_pede_so_o_que_falta(tmp_path):
    registrar_pdf()
    decisoes = pd.DataFrame({"numero_registro": [REGISTRO], "data_publicacao": [PUBLICACAO]})
    stj = raspador(tmp_path / "cache")
    for _ in range(2):
        saida = stj.baixar_acordaos(decisoes, tmp_path / "pdfs", retomada=tmp_path / "retomada")
    assert len(responses.calls) == 1
    assert Path(saida.caminho_acordao[0]).is_file()


def test_tabela_sem_as_colunas(tmp_path):
    with pytest.raises(ValueError, match="listar_decisoes sem as colunas"):
        raspador(tmp_path).baixar_acordaos(pd.DataFrame({"processo": ["REsp 1"]}))
