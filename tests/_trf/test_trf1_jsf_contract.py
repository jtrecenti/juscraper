"""Contratos do ``cpopg`` da família ``_trf``, com e sem peças, com o portal JSF do TRF1 (:class:`TRF1JSFScraper`).

Os testes eram do ``TRF1Scraper``, que passou à API JSON em novembro de 2026.
Os samples HTML do portal JSF dele (``tests/trf1/samples/cpopg``) seguem
cobrindo o código da família que o TRF5 e o TJPE usam: o TRF1 tinha outro host
(``pje1g-consultapublica.trf1.jus.br/consultapublica/``) e o formulário com
autocomplete ``classeJudicial`` + ``dataAutuacaoDecoration``.
"""
from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

from juscraper.courts._trf.base import _Consulta
from juscraper.courts._trf.download import MOVIMENTACOES, extract_documento_urls, paginacao_da_tabela
from juscraper.courts._trf.parse import parse_detail
from tests._helpers import corpo_form_parcial_matcher, load_sample, load_sample_bytes, urls_enviadas
from tests._trf._samples import cpopg_html
from tests._trf.trf1_jsf import TRF1JSFScraper

LIST_URL = f"{TRF1JSFScraper.BASE_URL}ConsultaPublica/listView.seam"
DETAIL_URL = f"{TRF1JSFScraper.BASE_URL}ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
DOC_URL = f"{TRF1JSFScraper.BASE_URL}ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
# Corpo da peça: o visualizador real do TRF5 (``trf5/cpopg/peca.html``), da
# mesma família; o portal JSF do TRF1 saiu do ar antes de ter sample da peça.
DOCUMENTO = load_sample_bytes("trf5", "cpopg/peca.html")


def _ate_a_busca(busca: str = "search_one_result.html", **kwargs: Any) -> None:
    """O formulário e a busca do TRF1, com o sample ``busca``."""
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample("trf1", "cpopg/form_initial.html"),
        content_type="text/html; charset=utf-8",
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf1", f"cpopg/{busca}"),
        content_type="text/xml; charset=utf-8",
        **kwargs,
    )


def test_paginacao_das_movimentacoes_traz_o_slider() -> None:
    """Detail HTML with > 15 movs surfaces the slider coordinates we need.

    O detalhe sem slider e com 106 movimentações (``detail_normal.html``) é
    recusado por ``paginacao_da_tabela``
    (``tests/_trf/test_conferencia_granular.py``).
    """
    detail = load_sample_bytes("trf1", "cpopg/detail_paginated.html").decode("latin-1")
    paginacao = paginacao_da_tabela(detail, MOVIMENTACOES, "TRF1")
    assert paginacao is not None
    info = paginacao.paginador
    assert info is not None
    assert info.max_pages > 1
    assert info.container_id != info.form_id
    assert info.slider_input_name.startswith(info.form_id + ":")
    assert info.ajax_source_name.startswith(info.form_id + ":")
    assert info.view_state


def test_mesclar_movimentacoes_acrescenta_no_tbody() -> None:
    """Splicing page-2 rows into page-1 tbody yields a single contiguous list."""
    # Page 1 (detail page) is latin-1; the AJAX page-2 fragment is UTF-8 — the
    # two endpoints of the same PJe deployment disagree on charset. Decode each
    # the way fetch_detail/fetch_movs_page do in production.
    detail = load_sample_bytes("trf1", "cpopg/detail_paginated.html").decode("latin-1")
    page_2 = load_sample_bytes("trf1", "cpopg/movs_page_2.html").decode("utf-8")
    page1_movs = parse_detail(detail)["movimentacoes"]
    merged_movs = parse_detail(MOVIMENTACOES.mesclar(detail, [page_2]))["movimentacoes"]
    assert len(page1_movs) == 15
    assert len(merged_movs) == 30
    assert merged_movs[:15] == page1_movs
    # Regression guard: page-2 rows must carry clean accents, not mojibake.
    # Decoding the UTF-8 fragment as latin-1 turns "petição" into "petiÃ§Ã£o".
    page2_text = " ".join(m["descricao"] for m in merged_movs[15:])
    # Mojibake: fragmento UTF-8 decodificado como latin-1.
    assert "Ã§" not in page2_text
    assert "Ã£" not in page2_text


def test_parse_detail_le_o_detalhe_do_trf1() -> None:
    """O detalhe do TRF1 tem o órgão e o endereço em negrito num painel de rótulo vazio."""
    row = parse_detail(load_sample_bytes("trf1", "cpopg/detail_normal.html").decode("latin-1"))
    assert row["processo"] is not None
    assert row["orgao_julgador"] == "2ª Vara Federal Cível e Criminal da SSJ de Anápolis-GO"
    assert row["endereco_orgao"].startswith("Avenida Universitária, Quadra 02")
    assert len(row["movimentacoes"]) == 15


@responses.activate
def test_cpopg_detalhe_sem_paginador_com_mais_de_15_movimentacoes_nao_sai_truncado() -> None:
    """O detalhe com 106 movimentações e sem o paginador sai ``resposta_inesperada``.

    Antes, o processo saía com as 15 movimentações da página 1 e sem
    ``motivo_falha``: a contagem do painel (106) não era lida, e a falta do
    slider virava página única.
    """
    _ate_a_busca(
        match=[
            corpo_form_parcial_matcher(
                {
                    "fPP:numProcesso-inputNumeroProcessoDecoration:"
                    "numProcesso-inputNumeroProcesso": "1003063-27.2023.4.01.3304",
                    "AJAXREQUEST": "_viewRoot",
                    "fPP:j_id248": "fPP:j_id248",
                    "fPP:dataAutuacaoDecoration:dataAutuacaoInicioInputDate": "",
                },
            ),
        ],
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf1", "cpopg/detail_normal.html"),
        content_type="text/html",
    )

    scraper = TRF1JSFScraper(sleep_time=0)
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = scraper.cpopg("10030632720234013304")

    assert len(df) == 1
    row = df.iloc[0]
    assert row["id_cnj"] == "10030632720234013304"
    assert row["motivo_falha"] == "resposta_inesperada"
    assert row["processo"] is None
    assert len(responses.calls) == 3  # formulário, busca e detalhe; nenhum POST do paginador


@responses.activate
def test_cpopg_missing_process_returns_row_with_only_id_cnj() -> None:
    """A CNJ that PJe can't find still yields a row keyed by ``id_cnj``."""
    _ate_a_busca("search_no_results.html")

    scraper = TRF1JSFScraper(sleep_time=0)
    df = scraper.cpopg("00000000019994010000")

    assert len(df) == 1
    row = df.iloc[0]
    assert row["id_cnj"] == "00000000019994010000"
    assert pd.isna(row.get("processo")) or row.get("processo") is None


def test_cpopg_rejects_unknown_kwargs() -> None:
    """Passing an unknown kwarg surfaces as a friendly ``TypeError``."""
    scraper = TRF1JSFScraper(sleep_time=0)
    with pytest.raises(TypeError, match="unexpected keyword"):
        scraper.cpopg("10030632720234013304", filtro_inexistente="x")


def test_cpopg_avisa_diretorio_sem_download_pecas(mocker, tmp_path) -> None:
    """``diretorio`` sem ``download_pecas=True`` não baixa peças: o pedido vira aviso, em vez de sumir."""
    scraper = TRF1JSFScraper(sleep_time=0)
    consultar = mocker.patch.object(scraper, "_consultar", return_value=_Consulta(None, None, [], []))
    diretorio = tmp_path / "pecas"
    with pytest.warns(UserWarning, match=r"^TRF1Scraper\.cpopg: diretorio=.*passe download_pecas=True\.$") as avisos:
        df = scraper.cpopg("10030632720234013304", diretorio=str(diretorio))
    assert len(avisos) == 1, "o aviso vem só do schema; o client não repete a regra"
    assert avisos[0].filename == __file__
    consultar.assert_called_once_with("10030632720234013304", None)
    assert "pecas" not in df.columns
    assert not diretorio.exists()


# --- peças (``download_pecas=True``) -----------------------------------------
# O detalhe do TRF1 (``trf1/cpopg/detail_normal.html``) tem 106 movimentações e
# veio sem o paginador, e por isso o ``cpopg`` o recusa; o fluxo das peças usa o
# detalhe JSF da família, de página única e com duas peças, que o código
# compartilhado lê do mesmo jeito. Pedidos, falhas e avisos das peças estão em
# ``test_pecas_cpopg.py``.


@pytest.mark.parametrize("tribunal", ["trf1", "trf5"])
def test_extract_documento_urls_acha_cada_peca_do_detalhe_uma_vez(tribunal: str) -> None:
    ids = [doc_id for _, doc_id in extract_documento_urls(cpopg_html(tribunal, "detail_normal.html"))]
    assert ids
    assert len(ids) == len(set(ids))
    assert extract_documento_urls("<html><body>nada</body></html>") == []


def test_cpopg_default_does_not_download_pecas() -> None:
    assert inspect.signature(TRF1JSFScraper(sleep_time=0).cpopg).parameters["download_pecas"].default is False


@responses.activate
def test_cpopg_with_download_pecas_handles_missing_process(tmp_path) -> None:
    """Processo não encontrado → ``pecas`` vazia, sem pedir documento."""
    _ate_a_busca("search_no_results.html")

    df = TRF1JSFScraper(sleep_time=0).cpopg("00000000019994010000", download_pecas=True, diretorio=str(tmp_path))

    assert df.iloc[0]["pecas"] == []
    assert not any("documentoSemLoginHTML" in url for url in urls_enviadas())


@responses.activate
def test_cpopg_with_download_pecas_uses_download_path_when_diretorio_omitted(tmp_path) -> None:
    """Sem ``diretorio``, as peças vão para o ``download_path`` do construtor."""
    detail = load_sample_bytes("_trf", "cpopg/detail_normal.html")
    _ate_a_busca()
    responses.add(responses.GET, DETAIL_URL, body=detail, content_type="text/html")
    n_pecas = len(extract_documento_urls(detail.decode("latin-1")))
    for _ in range(n_pecas):
        responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")

    df = TRF1JSFScraper(sleep_time=0, download_path=str(tmp_path)).cpopg("10004080820254013602", download_pecas=True)

    saved = df.iloc[0]["pecas"]
    assert len(saved) == n_pecas > 0
    assert all(Path(p).is_file() and Path(p).is_relative_to(tmp_path) for p in saved)
