"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""
import json
from typing import Any

import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjmt.acordao import CONSULTA_URL
from tests._helpers import load_sample_bytes

# A primeira monocrática de ``cjsg/monocraticas_publicacao_0001.json``, que a jurisprudência manda sem texto.
PROCESSO = "1014877-78.2019.8.11.0001"
NUMERO = "10148777820198110001"
ID = 84541950
CODIGO_2G = 2290382
CHAVE = "PJEDBRDZVQYMM"
PDF = load_sample_bytes("tjmt", "consulta_processual/decisao.pdf")


def sample(nome: str) -> dict[str, Any]:
    corpo: dict[str, Any] = json.loads(load_sample_bytes("tjmt", f"consulta_processual/{nome}"))
    return corpo


def registrar_autos(corpo: object) -> None:
    responses.add(
        responses.GET,
        f"{CONSULTA_URL}/ProcessosJudiciais/v2",
        json=corpo,
        match=[query_param_matcher({"Skip": "0", "Take": "20", "numeroUnico": NUMERO})],
    )


def registrar_documentos(corpo: object, codigo: int = CODIGO_2G) -> None:
    responses.add(responses.GET, f"{CONSULTA_URL}/ProcessosJudiciais/{NUMERO}/{codigo}", json=corpo)


def registrar_pdf(corpo: bytes = PDF, *, status: int = 200) -> None:
    responses.add(
        responses.GET,
        f"{CONSULTA_URL}/DocumentosProcessosJudiciais/{NUMERO}/{CODIGO_2G}/documentos/{CHAVE}",
        body=corpo,
        status=status,
        content_type="application/octet-stream",
    )


def registrar() -> None:
    """Os três pedidos da decisão, com os samples."""
    registrar_autos(sample("autos.json"))
    registrar_documentos(sample("documentos.json"))
    registrar_pdf()


def tabela(*ids: object, processo: object = PROCESSO) -> pd.DataFrame:
    return pd.DataFrame({"processo": [processo] * len(ids), "id": pd.Series(list(ids), dtype=object)})
