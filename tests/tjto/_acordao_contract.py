"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""

import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjto.acordao import DOCUMENTO_URL
from tests._helpers import load_sample_bytes

UUID = "f4b3440350bb6c8e6bdd708d78c43e85"
DOCUMENTO = load_sample_bytes("tjto", f"cjsg/documento_{UUID}.html")


def registrar(uuid: str, corpo: bytes = DOCUMENTO, status: int = 200, headers: dict | None = None) -> None:
    """O ``documento.php`` do ``uuid``, com o documento do sample ou outro corpo."""
    responses.add(
        responses.GET,
        DOCUMENTO_URL,
        body=corpo,
        status=status,
        headers=headers,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_matcher({"uuid": uuid})],
    )


def tabela(*uuids: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(uuids))], "uuid": list(uuids)})
