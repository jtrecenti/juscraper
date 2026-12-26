"""O ``cpopg`` do TRF6 traz todos os eventos: a página do processo só mostra os 10 últimos ao abrir (#1443)."""
from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.trf6 import client, download
from tests._helpers import load_sample_bytes, params_enviados
from tests.trf6._mock import achou, buscados, detalhe, eventos, form, redireciona

pytestmark = pytest.mark.usefixtures("pausas", "fake_captcha_solver")

CNJ = "10023458720224063801"
OUTRO = "10052295520234063801"
ULTIMOS = [str(n) for n in range(28, 18, -1)]
TODOS = [str(n) for n in range(28, 0, -1)]
CORTADO = "detail_sem_relacionados.html"
"""O detalhe do processo de 28 eventos, como o portal o serve sem ``eventos=true``: os 10 últimos e o link."""


def _consulta(**resposta: Any) -> None:
    """O formulário, a busca que acha o processo e a ``resposta`` ao detalhe; sem ela, a página com os 28 eventos."""
    form()
    redireciona()
    eventos(**resposta or {"body": load_sample_bytes("trf6", "cpopg/detail_todos_os_eventos.html")})


def _eventos(df: pd.DataFrame, linha: int = 0) -> list[str]:
    return [m["evento"] for m in df.iloc[linha]["movimentacoes"]]


@responses.activate
def test_traz_do_ultimo_evento_ao_primeiro_sem_pedir_a_pagina_cortada() -> None:
    _consulta()

    df = jus.scraper("trf6").cpopg(CNJ)

    assert _eventos(df) == TODOS
    assert df[["processo", "motivo_falha"]].to_numpy().tolist() == [["1002345-87.2022.4.06.3801", None]]
    assert [chamada.request.method for chamada in responses.calls] == ["GET", "POST", "GET"]
    enviado = params_enviados(responses.calls[-1].request)
    assert (enviado["acao"], enviado["eventos"], enviado["hash"]) == ("processo_seleciona_publica", "true", "0")


@responses.activate
def test_download_devolve_a_pagina_com_todos_e_o_parse_a_le_sem_aviso() -> None:
    _consulta()
    trf6 = jus.scraper("trf6")

    htmls = trf6.cpopg_download(CNJ)

    assert htmls == [detalhe("detail_todos_os_eventos.html")]
    assert _eventos(trf6.cpopg_parse(htmls, [CNJ])) == TODOS


@pytest.mark.parametrize(
    ("resposta", "motivo"),
    [({"status": 500}, "http_500"), ({"body": load_sample_bytes("trf6", f"cpopg/{CORTADO}")}, "resposta_inesperada")],
    ids=["http", "portal_ignora_o_parametro"],
)
@responses.activate
def test_detalhe_que_falha_ou_vem_cortado_sai_com_motivo_e_aviso(resposta: dict[str, Any], motivo: str) -> None:
    _consulta(**resposta)

    with pytest.warns(UserWarning, match=rf"^TRF6Scraper\.cpopg: .*{CNJ}: {motivo}"):
        df = jus.scraper("trf6").cpopg(CNJ)

    assert df[["processo", "motivo_falha"]].to_numpy().tolist() == [[None, motivo]]


def test_parse_de_html_cortado_avisa() -> None:
    """O HTML guardado por uma versão anterior."""
    with pytest.warns(UserWarning, match=rf"^TRF6Scraper\.cpopg_parse: .*{CNJ}: resposta_parcial.*só com a parte"):
        df = jus.scraper("trf6").cpopg_parse([detalhe(CORTADO)], [CNJ])

    assert _eventos(df) == ULTIMOS


def _gravar_pasta_antiga(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A pasta como a versão 0.7.0 a gravava: os 10 últimos eventos dos dois processos, sem motivo."""
    for _ in range(2):
        _consulta(body=load_sample_bytes("trf6", f"cpopg/{CORTADO}"))
    with monkeypatch.context() as antes:
        antes.setattr(download, "faltam_eventos", lambda _html: False)
        antes.setattr(client, "_marcar_eventos_cortados", lambda _retomada: None)
        antes.setattr(client, "_com_motivo_nos_cortados", lambda df: df)
        jus.scraper("trf6").cpopg([CNJ, OUTRO], retomada=pasta)


@responses.activate
def test_pasta_antiga_e_completada_pela_retomada(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gravar_pasta_antiga(tmp_path, monkeypatch)
    trf6 = jus.scraper("trf6")
    lida = trf6.cpopg_parse(tmp_path)
    assert (_eventos(lida), lida["motivo_falha"].tolist()) == (ULTIMOS, ["resposta_parcial"] * 2)
    for _ in range(2):
        _consulta()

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
        _consulta(status=500)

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
    achou(detalhe(CORTADO))
    trf6 = jus.scraper("trf6")

    tabelas = [trf6.cpopg([CNJ], retomada=tmp_path), trf6.cpopg([CNJ], retomada=tmp_path), trf6.cpopg_parse(tmp_path)]

    assert [(_eventos(df), df["motivo_falha"].tolist()) for df in tabelas] == [(ULTIMOS, [None])] * 3
    assert buscados() == [CNJ]
