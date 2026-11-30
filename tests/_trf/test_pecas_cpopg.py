"""Peças do ``cpopg(download_pecas=True)`` da família ``_trf``: pedidos, pasta, pausas, avisos e bloqueio.

Os cenários usam o formulário e a busca reais do TRF5 e o detalhe JSF de
página única da família (``tests/_trf/samples/cpopg/detail_normal.html``),
com duas peças, servido nos endereços do TRF5 (os mocks de
``tests/trf5/test_cpopg_pecas_contract.py``).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock, call

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning
from juscraper.courts._trf.download import extract_documento_urls
from juscraper.courts._trf.parse import parse_detail
from tests._helpers import chamadas_para, load_sample, load_sample_bytes, params_enviados, urls_enviadas
from tests.trf5.test_cpopg_pecas_contract import DETAIL_URL, DOC_URL, DOCUMENTO, HTML_LATIN1, LIST_URL

# O processo de ``trf5/cpopg/search_one_result.html``.
CNJ = "00584573120254058000"
OUTRO_CNJ = "00000000020994050000"
# Detalhe JSF de página única da família, com duas peças.
DETALHE_DUAS_PECAS = ("_trf", "cpopg/detail_normal.html")
# 403 do Akamai, no formato que os TRFs devolvem a IP bloqueado.
ACESSO_NEGADO = (
    b"<HTML><HEAD><TITLE>Access Denied</TITLE></HEAD><BODY><H1>Access Denied</H1>"
    b" Reference&#32;&#35;18&#46;27f62917&#46;1779623119&#46;a59b1f4c</BODY></HTML>"
)


def _detalhe() -> str:
    return load_sample_bytes(*DETALHE_DUAS_PECAS).decode("latin-1")


def _ate_o_detalhe() -> None:
    """Formulário e busca com um resultado do TRF5, e o detalhe de duas peças."""
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_one_result.html"))
    responses.add(responses.GET, DETAIL_URL, body=load_sample_bytes(*DETALHE_DUAS_PECAS), content_type=HTML_LATIN1)


def _peca(status: int = 200, body: bytes = DOCUMENTO) -> None:
    responses.add(responses.GET, DOC_URL, status=status, body=body, content_type="text/html")


@responses.activate
def test_pecas_sao_pedidas_com_o_ca_e_o_id_do_detalhe_e_gravadas_no_diretorio(tmp_path: Path) -> None:
    """Cada peça é pedida com o par ``ca``/``idProcessoDoc`` do detalhe e gravada em ``<diretorio>/<cnj>/<id>.html``."""
    documentos = extract_documento_urls(_detalhe())
    assert len(documentos) == 2
    _ate_o_detalhe()
    _peca()
    _peca()
    padrao = tmp_path / "padrao"

    df = jus.scraper("trf5", sleep_time=0, download_path=str(padrao)).cpopg(
        CNJ, download_pecas=True, diretorio=str(tmp_path / "pecas")
    )

    row = df.iloc[0]
    assert row["pecas"] == [str(tmp_path / "pecas" / CNJ / f"{doc_id}.html") for _, doc_id in documentos]
    assert all(Path(p).read_bytes() == DOCUMENTO for p in row["pecas"])
    assert not any(padrao.iterdir())
    pedidos = [params_enviados(r) for r in chamadas_para(DOC_URL)]
    assert [(p["ca"], p["idProcessoDoc"]) for p in pedidos] == documentos


@responses.activate
def test_pausa_sleep_time_antes_de_cada_peca(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Com ``sleep_time``, cada peça é pedida depois de uma pausa, inclusive a 1ª, que vem logo depois do detalhe."""
    sleep = Mock()
    monkeypatch.setattr("time.sleep", sleep)
    _ate_o_detalhe()
    _peca()
    _peca()

    df = jus.scraper("trf5", sleep_time=0.25).cpopg(CNJ, download_pecas=True, diretorio=str(tmp_path))

    assert len(df.iloc[0]["pecas"]) == 2
    assert df.iloc[0]["pecas_falhas"] == []
    assert sleep.call_args_list == [call(0.25)] * 2


@responses.activate
def test_peca_que_falha_sai_no_aviso_das_pecas_com_processo_e_id(tmp_path: Path) -> None:
    """A peça que falha fora do bloqueio entra num aviso próprio do ``cpopg``, com o processo, a peça e o motivo."""
    (_, id_1), (_, id_2) = extract_documento_urls(_detalhe())
    _ate_o_detalhe()
    _peca(status=404)
    _peca()

    with pytest.warns(UserWarning, match=r"^TRF5Scraper\.cpopg: 1 download\(s\) de peça") as avisos:
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ, download_pecas=True, diretorio=str(tmp_path))

    (aviso,) = avisos
    assert type(aviso.message) is UserWarning
    assert str(aviso.message) == (
        f"TRF5Scraper.cpopg: 1 download(s) de peça falharam. Falhas: processo {CNJ}, peça {id_1}: http_404. "
        "As peças que faltam estão na coluna pecas_falhas."
    )
    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert [Path(p).stem for p in row["pecas"]] == [id_2]


@responses.activate
def test_bloqueio_numa_peca_encerra_o_lote_preservando_o_detalhe_e_as_pecas_ja_salvas(tmp_path: Path) -> None:
    """O bloqueio anti-bot na 2ª peça encerra as peças e o lote, sem novos pedidos.

    O processo bloqueado sai com o detalhe, a 1ª peça e a 2ª em ``pecas_falhas``
    com ``bloqueio_anti_bot``; o CNJ seguinte sai com o mesmo motivo, sem
    detalhe e sem peças. O bloqueio sai só no aviso dos processos.
    """
    (_, id_1), (_, id_2) = extract_documento_urls(_detalhe())
    _ate_o_detalhe()
    _peca()
    _peca(status=403, body=ACESSO_NEGADO)

    with pytest.warns(BloqueioAntiBotWarning) as avisos:
        df = jus.scraper("trf5", sleep_time=0).cpopg([CNJ, OUTRO_CNJ], download_pecas=True, diretorio=str(tmp_path))

    bloqueado, seguinte = df.iloc[0], df.iloc[1]
    assert bloqueado["motivo_falha"] == "bloqueio_anti_bot"
    assert bloqueado["processo"] == parse_detail(_detalhe())["processo"] is not None
    assert bloqueado["pecas"] == [str(tmp_path / CNJ / f"{id_1}.html")]
    assert bloqueado["pecas_falhas"] == [{"id": id_2, "motivo_falha": "bloqueio_anti_bot"}]
    assert seguinte["motivo_falha"] == "bloqueio_anti_bot"
    assert seguinte["processo"] is None
    assert seguinte["pecas"] == []
    assert seguinte["pecas_falhas"] == []
    assert len(urls_enviadas()) == 5  # formulário, busca, detalhe e as duas peças
    (aviso,) = avisos
    assert str(aviso.message).startswith("TRF5Scraper.cpopg: 2 consulta(s) de processo falharam.")
