"""A lista de audiências públicas do STF simulada, para os contratos dela."""

from __future__ import annotations

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stf.audiencias import AUDIENCIAS_URL
from tests._helpers import load_sample_bytes

ULTIMA_PAGINA = "listar_audiencias/pagina_03.html"
PDF = b"%PDF-1.7\n1 0 obj\nendobj\n%%EOF\n"
EDITAL = "https://portal.stf.jus.br/processos/downloadPeca.asp?id=15378885006&ext=.pdf"
CRONOGRAMA = "https://www.stf.jus.br/arquivo/cms/audienciasPublicas/anexo/AUDIENCIA_PUBLICA__ANENCEFALOS__CRONOGRAMA.docx"


def registrar_pagina(pagina: int, sample: str = ULTIMA_PAGINA) -> None:
    responses.add(
        responses.GET, AUDIENCIAS_URL, body=load_sample_bytes("stf", sample), content_type="text/html",
        match=[query_param_matcher({"tipo": "realizada", "pagina": str(pagina)})],
    )
