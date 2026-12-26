"""O ``cpopg`` do TRF6 traz todos os eventos: a página do processo só mostra os 10 últimos (#1443)."""
from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning, ColetaParcialError
from juscraper.courts.trf6 import client
from tests._helpers import load_sample_bytes, params_enviados
from tests.trf6._mock import POST_URL, buscados, detalhe, eventos, eventos_pedidos, form, sem_link

pytestmark = pytest.mark.usefixtures("pausas", "fake_captcha_solver")

CNJ = "10023458720224063801"
OUTRO = "10052295520234063801"
ULTIMOS = [str(n) for n in range(28, 18, -1)]
TODOS = [str(n) for n in range(28, 0, -1)]
SEM_LISTA = "com os 10 últimos em movimentacoes"


def _detalhe() -> None:
    """O formulário e a busca que acha o processo de 28 eventos, com o link; a lista completa fica com o teste."""
    form()
    responses.add(responses.POST, POST_URL, body=load_sample_bytes("trf6", "cpopg/detail_sem_relacionados.html"))


def _lista_completa() -> None:
    eventos(body=load_sample_bytes("trf6", "cpopg/detail_todos_os_eventos.html"))


def _eventos(df: pd.DataFrame, linha: int = 0) -> list[str]:
    return [m["evento"] for m in df.iloc[linha]["movimentacoes"]]


@responses.activate
def test_traz_do_ultimo_evento_ao_primeiro() -> None:
    _detalhe()
    _lista_completa()

    df = jus.scraper("trf6").cpopg(CNJ)

    assert _eventos(df) == TODOS
    assert df["motivo_falha"].tolist() == [None]
    assert df.loc[0, "processo"] == "1002345-87.2022.4.06.3801"
    enviado = params_enviados(responses.calls[-1].request)
    assert (enviado["acao"], enviado["num_processo"], enviado["eventos"]) == ("processo_seleciona_publica", CNJ, "true")
    assert enviado["hash"]


@responses.activate
def test_download_devolve_a_pagina_com_todos_e_o_parse_a_le_sem_aviso() -> None:
    _detalhe()
    _lista_completa()
    trf6 = jus.scraper("trf6")

    htmls = trf6.cpopg_download(CNJ)

    assert htmls == [detalhe("detail_todos_os_eventos.html")]
    assert _eventos(trf6.cpopg_parse(htmls, [CNJ])) == TODOS


@responses.activate
def test_detalhe_sem_o_link_nao_faz_outro_pedido() -> None:
    form()
    responses.add(responses.POST, POST_URL, body=load_sample_bytes("trf6", "cpopg/detail_todos_os_eventos.html"))

    df = jus.scraper("trf6").cpopg(CNJ)

    assert (_eventos(df), eventos_pedidos()) == (TODOS, 0)


@responses.activate
def test_vinculos_nao_pede_a_lista_de_eventos() -> None:
    _detalhe()

    jus.scraper("trf6").vinculos(CNJ)

    assert (len(buscados()), eventos_pedidos()) == (1, 0)


@pytest.mark.parametrize(
    ("resposta", "motivo"),
    [
        ({"status": 500}, "http_500"),
        ({"body": requests.ReadTimeout()}, "timeout"),
        ({"body": load_sample_bytes("trf6", "cpopg/form_initial.html")}, "resposta_inesperada"),
        ({"body": load_sample_bytes("trf6", "cpopg/detail_sem_relacionados.html")}, "resposta_inesperada"),
    ],
    ids=["http", "timeout", "formulario", "ainda_com_o_link"],
)
@responses.activate
def test_lista_que_falha_deixa_os_ultimos_com_motivo_e_aviso(resposta: dict[str, Any], motivo: str) -> None:
    _detalhe()
    eventos(**resposta)

    with pytest.warns(UserWarning, match=rf"^TRF6Scraper\.cpopg: .*{CNJ}: {motivo}.*{SEM_LISTA}"):
        df = jus.scraper("trf6").cpopg(CNJ)

    assert _eventos(df) == ULTIMOS
    assert df[["processo", "motivo_falha"]].to_numpy().tolist() == [["1002345-87.2022.4.06.3801", motivo]]


@responses.activate
def test_desafio_do_f5_na_lista_encerra_o_lote() -> None:
    _detalhe()
    eventos(body=load_sample_bytes("trf6", "cpopg/form_desafio_f5.html"))

    with pytest.warns(BloqueioAntiBotWarning, match="2 consulta"):
        df = jus.scraper("trf6").cpopg([CNJ, OUTRO])

    assert df["motivo_falha"].tolist() == ["bloqueio_anti_bot"] * 2
    assert _eventos(df) == ULTIMOS
    assert buscados() == [CNJ]


def test_parse_de_html_cortado_avisa() -> None:
    """O HTML guardado por uma versão anterior, ou aquele cuja lista completa falhou."""
    with pytest.warns(UserWarning, match=rf"^TRF6Scraper\.cpopg_parse: .*{CNJ}: resposta_parcial.*{SEM_LISTA}"):
        df = jus.scraper("trf6").cpopg_parse([detalhe("detail_sem_relacionados.html")], [CNJ])

    assert _eventos(df) == ULTIMOS


@responses.activate
def test_retomada_pede_de_novo_a_lista_que_falhou(tmp_path: Path) -> None:
    _detalhe()
    eventos(status=500)
    trf6 = jus.scraper("trf6")
    with pytest.warns(UserWarning, match="http_500"):
        trf6.cpopg([CNJ], retomada=tmp_path)
    _detalhe()
    _lista_completa()

    df = trf6.cpopg([CNJ], retomada=tmp_path)

    assert (_eventos(df), df["motivo_falha"].tolist()) == (TODOS, [None])
    assert _eventos(trf6.cpopg([CNJ], retomada=tmp_path)) == TODOS
    assert buscados() == [CNJ] * 2


def _gravar_pasta_antiga(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A pasta como a versão 0.7.0 a gravava: os 10 últimos eventos dos dois processos, sem motivo."""
    _detalhe()
    _detalhe()
    with monkeypatch.context() as antes:
        antes.setattr(client, "link_dos_eventos", lambda _html: None)
        antes.setattr(client, "_marcar_eventos_cortados", lambda _retomada: None)
        jus.scraper("trf6").cpopg([CNJ, OUTRO], retomada=pasta)


@responses.activate
def test_pasta_antiga_e_completada_pela_retomada(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gravar_pasta_antiga(tmp_path, monkeypatch)
    trf6 = jus.scraper("trf6")
    lida = trf6.cpopg_parse(tmp_path)
    assert (_eventos(lida), lida["motivo_falha"].tolist()) == (ULTIMOS, ["resposta_parcial"] * 2)
    for _ in range(2):
        _detalhe()
        _lista_completa()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = trf6.cpopg([CNJ, OUTRO], retomada=tmp_path)

    assert (_eventos(df), _eventos(df, 1), df["motivo_falha"].tolist()) == (TODOS, TODOS, [None, None])


@responses.activate
def test_pasta_antiga_fica_com_o_que_tem_se_a_consulta_refeita_falha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gravar_pasta_antiga(tmp_path, monkeypatch)
    for _ in range(2):
        form()
        responses.add(responses.POST, POST_URL, status=500)

    with (
        pytest.warns(UserWarning, match=f"{CNJ}: resposta_parcial"),
        pytest.warns(UserWarning, match=f"voltou sem os dados de 2 item.*{CNJ}: http_500"),
    ):
        df = jus.scraper("trf6").cpopg([CNJ, OUTRO], retomada=tmp_path)

    assert (_eventos(df), df["motivo_falha"].tolist()) == (ULTIMOS, ["resposta_parcial"] * 2)


@responses.activate
def test_pasta_antiga_no_lote_que_para_traz_o_motivo_no_resultado_parcial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gravar_pasta_antiga(tmp_path, monkeypatch)
    form("cpopg/form_desafio_f5.html")

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("trf6").cpopg([CNJ, OUTRO], retomada=tmp_path)

    assert erro.value.resultado["motivo_falha"].tolist() == ["resposta_parcial"] * 2


@responses.activate
def test_lista_completa_de_10_sem_o_evento_1_nao_e_pedida_de_novo(tmp_path: Path) -> None:
    """Sem o link, a página está completa, mesmo que um evento falte na numeração: vale também na pasta."""
    form()
    responses.add(responses.POST, POST_URL, body=sem_link("detail_sem_relacionados.html"))
    trf6 = jus.scraper("trf6")

    tabelas = [trf6.cpopg([CNJ], retomada=tmp_path), trf6.cpopg([CNJ], retomada=tmp_path), trf6.cpopg_parse(tmp_path)]

    assert [(_eventos(df), df["motivo_falha"].tolist()) for df in tabelas] == [(ULTIMOS, [None])] * 3
    assert buscados() == [CNJ]
