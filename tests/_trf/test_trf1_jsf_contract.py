"""Contratos do ``cpopg`` da família ``_trf`` com o portal JSF do TRF1 (:class:`TRF1JSFScraper`).

Os testes eram do ``TRF1Scraper``, que passou à API JSON em novembro de 2026.
Os samples HTML do portal JSF dele (``tests/trf1/samples/cpopg``) seguem
cobrindo o código da família que o TRF5 e o TJPE usam: o TRF1 tinha outro host
(``pje1g-consultapublica.trf1.jus.br/consultapublica/``) e o formulário com
autocomplete ``classeJudicial`` + ``dataAutuacaoDecoration``.
"""
from __future__ import annotations

import pandas as pd
import pytest
import responses

from juscraper.courts._trf.base import _Consulta
from juscraper.courts._trf.download import MOVIMENTACOES, paginacao_da_tabela
from juscraper.courts._trf.parse import parse_detail
from tests._helpers import corpo_form_parcial_matcher, load_sample, load_sample_bytes
from tests._trf.trf1_jsf import TRF1JSFScraper

LIST_URL = (
    "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    "ConsultaPublica/listView.seam"
)
DETAIL_URL = (
    "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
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
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample("trf1", "cpopg/form_initial.html"),
        content_type="text/html; charset=utf-8",
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf1", "cpopg/search_one_result.html"),
        content_type="text/xml; charset=utf-8",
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
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample("trf1", "cpopg/form_initial.html"),
        content_type="text/html; charset=utf-8",
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf1", "cpopg/search_no_results.html"),
        content_type="text/xml; charset=utf-8",
    )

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
