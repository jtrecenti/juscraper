"""O que outros testes usam de ``test_sentenca_contract.py``, fora dele para não os acoplar."""

import json
from urllib.parse import parse_qsl, urlsplit

import responses
from responses.matchers import query_param_matcher

from juscraper.courts._esaj.pasta import parse_parametros_pasta
from tests._helpers import PDF_FALSO, load_sample, load_sample_bytes

ESAJ = "https://esaj.tjsp.jus.br"


CD_PROCESSO, CD_FORO, CD_DOCUMENTO = "3I0006RUY0000", "126", "167379827"


_PASTA = json.loads(load_sample("tjsp", "documentos/redirecionamentos.json"))[f"sentenca_{CD_DOCUMENTO}"]


def _registrar_sentenca(cd_documento=CD_DOCUMENTO, pdf=PDF_FALSO):
    responses.add(
        responses.GET,
        f"{ESAJ}/cjpg/obterArquivo.do",
        status=302,
        headers={"Location": _PASTA},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        _PASTA.split("?")[0],
        body=load_sample_bytes("tjsp", f"documentos/pasta_{CD_DOCUMENTO}.html"),
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher(dict(parse_qsl(urlsplit(_PASTA).query, keep_blank_values=True)))],
    )
    parametros = parse_parametros_pasta(load_sample("tjsp", f"documentos/pasta_{CD_DOCUMENTO}.html"))
    responses.add(
        responses.GET,
        f"{ESAJ}/pastadigital/getPDF.do",
        body=pdf,
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )
