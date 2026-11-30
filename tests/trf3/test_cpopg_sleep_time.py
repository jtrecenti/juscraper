"""O ``sleep_time`` do construtor espaça todas as requisições do ``cpopg`` do TRF3.

A pausa vale entre dois CNJs do lote, entre duas páginas do mesmo recurso e
antes de cada peça. Os cenários são os processos reais ``normal`` (8 páginas
de movimentações) e ``paginado`` (5 páginas de movimentações e 3 documentos).
"""

from __future__ import annotations

import responses

import juscraper as jus
from juscraper.courts.trf3.download import BASE_URL_1G, documento_download_url
from juscraper.utils.cnj import clean_cnj
from tests._helpers import load_sample_bytes
from tests.trf3._api import carregar, numero_do_cenario, registrar_processo

PAUSA = 0.25


@responses.activate
def test_sleep_time_entre_cnjs_e_entre_paginas_dos_recursos(mocker) -> None:
    """Dois processos: 7 pausas nas movimentações do ``normal``, 1 entre os CNJs e 4 nas do ``paginado``."""
    sleep = mocker.patch("time.sleep")
    for cenario in ("normal", "paginado"):
        registrar_processo(BASE_URL_1G, "cpopg", cenario)
    cnjs = [clean_cnj(numero_do_cenario("cpopg", cenario)) for cenario in ("normal", "paginado")]

    df = jus.scraper("trf3", sleep_time=PAUSA).cpopg(cnjs)

    assert df["motivo_falha"].isna().all()
    assert sleep.call_args_list == [mocker.call(PAUSA)] * (7 + 1 + 4)


@responses.activate
def test_sleep_time_antes_de_cada_peca(mocker, tmp_path) -> None:
    """Com ``download_pecas``, as 3 peças somam 3 pausas às 4 das páginas de movimentações."""
    sleep = mocker.patch("time.sleep")
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    ids = [doc["id"] for doc in carregar("cpopg", "paginado_documentos_page_0.json")["result"]]
    for id_documento in ids:
        responses.add(
            responses.GET,
            documento_download_url(BASE_URL_1G, id_documento),
            body=load_sample_bytes("trf3", "cpopg_pecas/documento.pdf"),
            content_type="application/pdf",
        )
    cnj = clean_cnj(numero_do_cenario("cpopg", "paginado"))

    df = jus.scraper("trf3", sleep_time=PAUSA).cpopg(cnj, download_pecas=True, diretorio=str(tmp_path))

    assert len(df.iloc[0]["pecas"]) == len(ids) == 3
    assert sleep.call_args_list == [mocker.call(PAUSA)] * (4 + 3)
