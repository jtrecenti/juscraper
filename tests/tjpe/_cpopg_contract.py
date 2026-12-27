"""O que outros testes usam de ``test_cpopg_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import responses

from tests._helpers import load_sample, load_sample_bytes

BASE = "https://pje.cloud.tjpe.jus.br/1g/"

LIST_URL = BASE + "ConsultaPublica/listView.seam"

DETAIL_URL = BASE + "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"

DOC_URL = BASE + "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"

# Corpo da peça: o visualizador real (``peca.html``, gravado por
# ``tests/fixtures/capture/tjpe_cpopg.py``), que o download confere pelo link
# "Gerar PDF" e grava sem mudar um byte.
DOCUMENTO = load_sample_bytes("tjpe", "cpopg/peca.html")

# O processo de ``search_one_result.html`` e ``detail_normal.html``
# (``FOUND_CNJ`` do script de captura).
CNJ = "00147006920218172370"


def registrar_form(status: int = 200):
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("tjpe", "cpopg/form_initial.html"),
        status=status,
        content_type="text/html;charset=ISO-8859-1",
    )


def registrar_busca(sample: str = "cpopg/search_one_result.html"):
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("tjpe", sample),
        content_type="text/xml; charset=utf-8",
    )


def registrar_detalhe(detalhe: str | bytes = "cpopg/detail_normal.html"):
    """O detalhe: os bytes dados ou o sample ``detalhe``."""
    if isinstance(detalhe, str):
        detalhe = load_sample_bytes("tjpe", detalhe)
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=detalhe,
        content_type="text/html",
    )
