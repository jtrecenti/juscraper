"""O que outros testes usam de ``test_cjpg_contract.py``, fora dele para não os acoplar."""

import json
from urllib.parse import parse_qsl

import responses
from responses.matchers import query_param_matcher

from juscraper.courts._esaj.pasta import parse_parametros_pasta
from tests._helpers import PDF_FALSO, load_sample, load_sample_bytes
from tests.fixtures.capture._util import make_tjsp_cjpg_params

ESAJ = "https://esaj.tjms.jus.br"


# O primeiro resultado de cjpg/results_normal_page_01.html. No TJMS o nm_alias vem preenchido.
CD_PROCESSO, CD_FORO, NM_ALIAS, CD_DOCUMENTO = "0I0008KCG0000", "18", "PG5MS", "158709214"


_PASTA = json.loads(load_sample("tjms", "cjpg/redirecionamentos.json"))[f"sentenca_{CD_DOCUMENTO}"]


def _add_pesquisar(pesquisa: str, sample: str) -> None:
    esperado = {k: v for k, v in make_tjsp_cjpg_params(pesquisa).items() if v is not None}
    responses.add(
        responses.GET,
        f"{ESAJ}/cjpg/pesquisar.do",
        body=load_sample_bytes("tjms", sample),
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(esperado)],
    )


def _add_trocar_de_pagina(pagina: int, sample: str) -> None:
    responses.add(
        responses.GET,
        f"{ESAJ}/cjpg/trocarDePagina.do",
        body=load_sample_bytes("tjms", sample),
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"pagina": str(pagina), "conversationId": ""})],
    )


def _registrar_sentenca() -> None:
    responses.add(
        responses.GET,
        f"{ESAJ}/cjpg/obterArquivo.do",
        status=302,
        headers={"Location": _PASTA},
        match=[query_param_matcher({"cdDocumento": CD_DOCUMENTO}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        _PASTA.split("?")[0],
        body=load_sample_bytes("tjms", f"cjpg/pasta_{CD_DOCUMENTO}.html"),
        content_type="text/html;charset=UTF-8",
    )
    parametros = parse_parametros_pasta(load_sample("tjms", f"cjpg/pasta_{CD_DOCUMENTO}.html"))
    responses.add(
        responses.GET,
        f"{ESAJ}/pastadigital/getPDF.do",
        body=PDF_FALSO,
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )
