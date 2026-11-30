"""Baixar de novo as peças de um processo no mesmo ``diretorio`` do TRF3."""

from __future__ import annotations

from pathlib import Path

import responses

import juscraper as jus
from juscraper.courts.trf3.download import BASE_URL_1G, documento_download_url
from juscraper.utils.cnj import clean_cnj
from tests._helpers import load_sample_bytes
from tests.trf3._api import carregar, numero_do_cenario, registrar_processo


@responses.activate
def test_segunda_chamada_no_mesmo_diretorio_regrava_as_pecas(tmp_path) -> None:
    """A pasta do processo já criada pela chamada anterior não derruba a seguinte, que regrava os PDFs."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    pdf = load_sample_bytes("trf3", "cpopg_pecas/documento.pdf")
    for doc in carregar("cpopg", "paginado_documentos_page_0.json")["result"]:
        responses.add(
            responses.GET,
            documento_download_url(BASE_URL_1G, doc["id"]),
            body=pdf,
            content_type="application/pdf",
        )
    cnj = clean_cnj(numero_do_cenario("cpopg", "paginado"))
    scraper = jus.scraper("trf3", sleep_time=0)

    primeira = scraper.cpopg(cnj, download_pecas=True, diretorio=str(tmp_path))
    for caminho in primeira.iloc[0]["pecas"]:
        Path(caminho).write_bytes(b"")
    segunda = scraper.cpopg(cnj, download_pecas=True, diretorio=str(tmp_path))

    assert segunda.iloc[0]["pecas"] == primeira.iloc[0]["pecas"]
    assert len(segunda.iloc[0]["pecas"]) == 3
    assert segunda.iloc[0]["pecas_falhas"] == []
    assert all(Path(caminho).read_bytes() == pdf for caminho in segunda.iloc[0]["pecas"])
