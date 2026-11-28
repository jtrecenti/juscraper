"""Offline contract tests for ``TRF5Scraper.cpopg(download_pecas=True, ...)``.

Mirrors the other PJe JSF suite: TRF1 and TRF5 share the same
``documentoSemLoginHTML.seam?ca=...&idProcessoDoc=...`` URL shape.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import responses

import juscraper as jus
from tests._helpers import load_sample, load_sample_bytes

# O TRF5 serve o formulário e o detalhe em latin-1, com este cabeçalho; os
# samples guardam os bytes crus.
HTML_LATIN1 = "text/html;charset=ISO-8859-1"
LIST_URL = "https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/listView.seam"
DETAIL_URL = (
    "https://pje1g.trf5.jus.br/pjeconsulta/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
)
DOC_URL = (
    "https://pje1g.trf5.jus.br/pjeconsulta/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
)
# Corpo da peça: o download só grava os bytes, sem ler o conteúdo, então
# qualquer HTML serve.
DOCUMENTO = b"<html><body><p>Despacho</p></body></html>"


def test_extract_documento_urls_finds_all_pecas_in_detail() -> None:
    from juscraper.courts._trf.download import extract_documento_urls

    detail = load_sample_bytes("trf5", "cpopg/detail_normal.html").decode("latin-1")
    urls = extract_documento_urls(detail)
    assert len(urls) >= 1
    ids = [d for _, d in urls]
    assert len(ids) == len(set(ids))


def test_extract_documento_urls_empty_when_no_pecas() -> None:
    from juscraper.courts._trf.download import extract_documento_urls

    assert extract_documento_urls("<html><body>nada</body></html>") == []


def test_cpopg_default_does_not_download_pecas(tmp_path) -> None:
    scraper = jus.scraper("trf5", sleep_time=0, download_path=str(tmp_path))
    import inspect

    sig = inspect.signature(scraper.cpopg)
    assert sig.parameters["download_pecas"].default is False


@responses.activate
def test_cpopg_with_download_pecas_writes_files_and_adds_column(tmp_path) -> None:
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/form_initial.html"),
        content_type=HTML_LATIN1,
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf5", "cpopg/search_one_result.html"),
        content_type="text/xml; charset=utf-8",
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/detail_normal.html"),
        content_type=HTML_LATIN1,
    )
    from juscraper.courts._trf.download import extract_documento_urls

    n_pecas = len(
        extract_documento_urls(
            load_sample_bytes("trf5", "cpopg/detail_normal.html").decode("latin-1")
        )
    )
    for _ in range(n_pecas):
        responses.add(
            responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html"
        )

    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg(
        "08000350720234058000", download_pecas=True, diretorio=str(tmp_path)
    )
    assert "pecas" in df.columns
    saved = df.iloc[0]["pecas"]
    assert len(saved) == n_pecas
    for p in saved:
        assert Path(p).is_file()


@responses.activate
def test_peca_redirecionada_ao_formulario_nao_vira_arquivo(tmp_path) -> None:
    """Com o token ``ca`` vencido, o PJe redireciona a peça ao formulário de busca (visto no TRF5 em 28/11/2026).

    Antes, o formulário era gravado como a peça; agora a peça vai para
    ``pecas_falhas`` com ``resposta_inesperada`` e o processo segue com o detalhe.
    """
    from juscraper.courts._trf.download import extract_documento_urls

    detail = load_sample_bytes("trf5", "cpopg/detail_normal.html")
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_one_result.html"))
    responses.add(responses.GET, DETAIL_URL, body=detail, content_type=HTML_LATIN1)
    responses.add(responses.GET, DOC_URL, status=302, headers={"Location": LIST_URL})
    (id_peca,) = [doc_id for _, doc_id in extract_documento_urls(detail.decode("latin-1"))]

    with pytest.warns(UserWarning, match="pecas_falhas"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(
            "00584573120254058000", download_pecas=True, diretorio=str(tmp_path)
        )

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert row["processo"] == "0058457-31.2025.4.05.8000"
    assert row["pecas"] == []
    assert row["pecas_falhas"] == [{"id": id_peca, "motivo_falha": "resposta_inesperada"}]
    assert not any(tmp_path.rglob("*.html"))
