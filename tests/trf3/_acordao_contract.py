"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.trf3.acordao import ACORDAOS_URL, LISTA_URL
from tests._helpers import load_sample_bytes

#: Uma linha de ``acordaos_2012.html``: o portal lista também outro acórdão do processo, de 28/03/2014.
PROCESSO = "0017112-74.2011.4.03.0000"
PUBLICACAO = dt.date(2012, 11, 23)
ROTA = "BuscarDocumentoGedpro/2468852"
#: Uma linha de ``results_normal_page_01.html``, do PJe, com outro acórdão em 22/09/2026.
PROCESSO_PJE = "5001743-27.2026.4.03.0000"
PUBLICACAO_PJE = dt.date(2026, 7, 7)
ROTA_PJE = "BuscarDocumentoPje/382157199"


def sample(nome: str) -> bytes:
    """O sample ``cjsg/acordao_<nome>.html``."""
    return load_sample_bytes("trf3", f"cjsg/acordao_{nome}.html")


def registrar_lista(processo: str, corpo: bytes, status: int = 200) -> None:
    responses.add(
        responses.GET,
        LISTA_URL,
        body=corpo,
        status=status,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"processo": re.sub(r"\D", "", processo)})],
    )


def registrar_documento(rota: str, corpo: bytes) -> None:
    responses.add(responses.GET, f"{ACORDAOS_URL}Acordao/{rota}", body=corpo)


def registrar_acordao() -> None:
    """A lista e o documento de :data:`PROCESSO`."""
    registrar_lista(PROCESSO, sample("lista_gedpro"))
    registrar_documento(ROTA, sample("documento_gedpro"))


def tabela(*linhas: tuple[object, object]) -> pd.DataFrame:
    return pd.DataFrame(list(linhas), columns=["processo", "data_publicacao"], dtype=object)
