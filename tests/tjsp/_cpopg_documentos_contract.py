"""O que outros testes usam de ``test_cpopg_documentos_contract.py``, fora dele para não os acoplar."""

import json
from urllib.parse import parse_qsl, urlsplit

import responses
from responses.matchers import query_param_matcher

from juscraper.courts._esaj.pasta import parse_parametros_pasta
from tests._helpers import PDF_FALSO, load_sample, load_sample_bytes
from tests.tjsp._cpopg_contract import (
    CURSOR_PAGINA_2,
    CURSOR_PAGINA_3,
    ESAJ,
    _registrar_busca_incidente,
    _registrar_pagina_movimentacoes,
)

PUBLICOS = ("186579563", "175634201")


ROTA_DOCUMENTO = "abrirDocumentoVinculadoMovimentacao.do"


_REDIRECIONAMENTOS = json.loads(load_sample("tjsp", "documentos/redirecionamentos.json"))


_HTML = "text/html;charset=UTF-8"


def _registrar_processo():
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)


def _registrar_documento(cd_documento, pasta=None, pdf=PDF_FALSO):
    """302 do eSAJ para a pasta gravada, a pasta (ou ``pasta``) e o ``getPDF.do`` dela."""
    destino = _REDIRECIONAMENTOS[f"movimentacao_{cd_documento}"]
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}",
        status=302,
        headers={"Location": destino},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    corpo = pasta if pasta is not None else load_sample_bytes("tjsp", f"documentos/pasta_{cd_documento}.html")
    responses.add(
        responses.GET,
        destino.split("?")[0],
        body=corpo,
        content_type=_HTML,
        match=[query_param_matcher(dict(parse_qsl(urlsplit(destino).query, keep_blank_values=True)))],
    )
    parametros = parse_parametros_pasta(load_sample("tjsp", f"documentos/pasta_{cd_documento}.html"))
    responses.add(
        responses.GET,
        f"{ESAJ}/pastadigital/getPDF.do",
        body=pdf,
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )
