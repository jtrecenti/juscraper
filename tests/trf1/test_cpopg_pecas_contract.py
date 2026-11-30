"""Offline contract tests for ``TRF1Scraper.cpopg(download_pecas=True, ...)``.

Mirrors the other PJe JSF suite: TRF1 and TRF5 share the same
``documentoSemLoginHTML.seam?ca=...&idProcessoDoc=...`` URL shape.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import responses

import juscraper as jus
from tests._helpers import load_sample, load_sample_bytes, urls_enviadas

LIST_URL = (
    "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    "ConsultaPublica/listView.seam"
)
DETAIL_URL = (
    "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
)
DOC_URL = (
    "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
)
# Corpo da peça: o download só grava os bytes, sem ler o conteúdo, então
# qualquer HTML serve.
DOCUMENTO = b"<html><body><p>Despacho</p></body></html>"
# Detalhe do fluxo das peças. O do TRF1 (``trf1/cpopg/detail_normal.html``)
# tem 106 movimentações e veio sem o paginador, e por isso o ``cpopg`` o
# recusa (``resposta_inesperada``); o fluxo das peças usa o detalhe JSF da
# família, de página única, que o código compartilhado lê do mesmo jeito.
DETALHE_PAGINA_UNICA = ("_trf", "cpopg/detail_normal.html")


def test_extract_documento_urls_finds_all_pecas_in_detail() -> None:
    from juscraper.courts._trf.download import extract_documento_urls

    detail = load_sample_bytes("trf1", "cpopg/detail_normal.html").decode("latin-1")
    urls = extract_documento_urls(detail)
    assert len(urls) >= 1
    ids = [d for _, d in urls]
    assert len(ids) == len(set(ids))


def test_extract_documento_urls_empty_when_no_pecas() -> None:
    from juscraper.courts._trf.download import extract_documento_urls

    assert extract_documento_urls("<html><body>nada</body></html>") == []


def test_cpopg_default_does_not_download_pecas(tmp_path) -> None:
    scraper = jus.scraper("trf1", sleep_time=0, download_path=str(tmp_path))
    import inspect

    sig = inspect.signature(scraper.cpopg)
    assert sig.parameters["download_pecas"].default is False


@responses.activate
def test_cpopg_recusa_download_pecas_posicional() -> None:
    """``cpopg(cnj, True)`` levanta ``TypeError`` antes de qualquer requisição: o atalho posicional saiu na 0.6.0."""
    argumentos = ("0000000-00.0000.0.00.0000", True)
    scraper: Any = jus.scraper("trf1", sleep_time=0)  # o mypy recusaria a chamada errada de propósito
    with pytest.raises(TypeError, match="positional argument"):
        scraper.cpopg(*argumentos)
    assert not responses.calls


@responses.activate
def test_cpopg_with_download_pecas_writes_files_and_adds_column(tmp_path) -> None:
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
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes(*DETALHE_PAGINA_UNICA),
        content_type="text/html",
    )
    from juscraper.courts._trf.download import extract_documento_urls

    n_pecas = len(
        extract_documento_urls(
            load_sample_bytes(*DETALHE_PAGINA_UNICA).decode("latin-1")
        )
    )
    for _ in range(n_pecas):
        responses.add(
            responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html"
        )

    scraper = jus.scraper("trf1", sleep_time=0)
    df = scraper.cpopg(
        "10004080820254013602", download_pecas=True, diretorio=str(tmp_path)
    )
    assert "pecas" in df.columns
    saved = df.iloc[0]["pecas"]
    assert len(saved) == n_pecas
    for p in saved:
        assert Path(p).is_file()


@responses.activate
def test_cpopg_with_download_pecas_handles_missing_process(tmp_path) -> None:
    """Processo não encontrado → ``pecas`` vazia, sem pedir documento."""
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

    df = jus.scraper("trf1", sleep_time=0).cpopg(
        "00000000019994010000", download_pecas=True, diretorio=str(tmp_path)
    )

    assert df.iloc[0]["pecas"] == []
    assert not any("documentoSemLoginHTML" in url for url in urls_enviadas())


@responses.activate
def test_cpopg_with_download_pecas_continues_after_peca_error(tmp_path, caplog) -> None:
    """404 na primeira peça vai para ``pecas_falhas`` com aviso; as demais continuam sendo gravadas."""
    from juscraper.courts._trf.download import extract_documento_urls

    detail = load_sample_bytes(*DETALHE_PAGINA_UNICA)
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
    )
    responses.add(responses.GET, DETAIL_URL, body=detail, content_type="text/html")
    ids = [doc_id for _, doc_id in extract_documento_urls(detail.decode("latin-1"))]
    assert len(ids) > 1
    # 404 não é retentado, então a primeira peça falha de imediato.
    responses.add(responses.GET, DOC_URL, status=404)
    for _ in ids[1:]:
        responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")

    with caplog.at_level("WARNING", logger="juscraper._trf"), pytest.warns(UserWarning, match="pecas_falhas"):
        df = jus.scraper("trf1", sleep_time=0).cpopg(
            "10004080820254013602", download_pecas=True, diretorio=str(tmp_path)
        )

    saved = df.iloc[0]["pecas"]
    assert [Path(p).stem for p in saved] == ids[1:]
    assert df.iloc[0]["pecas_falhas"] == [{"id": ids[0], "motivo_falha": "http_404"}]
    assert f"Erro ao baixar peça {ids[0]}" in caplog.text


@responses.activate
def test_cpopg_with_download_pecas_uses_download_path_when_diretorio_omitted(tmp_path) -> None:
    """Sem ``diretorio``, as peças vão para o ``download_path`` do construtor."""
    from juscraper.courts._trf.download import extract_documento_urls

    detail = load_sample_bytes(*DETALHE_PAGINA_UNICA)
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
    )
    responses.add(responses.GET, DETAIL_URL, body=detail, content_type="text/html")
    n_pecas = len(extract_documento_urls(detail.decode("latin-1")))
    for _ in range(n_pecas):
        responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")

    df = jus.scraper("trf1", sleep_time=0, download_path=str(tmp_path)).cpopg(
        "10004080820254013602", download_pecas=True
    )

    saved = df.iloc[0]["pecas"]
    assert len(saved) == n_pecas > 0
    assert all(Path(p).is_file() and Path(p).is_relative_to(tmp_path) for p in saved)
