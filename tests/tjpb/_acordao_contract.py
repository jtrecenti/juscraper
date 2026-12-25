"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""

import json
from typing import Any

import pandas as pd
import responses

from tests._helpers import load_sample

ID_ACORDAO = "AZGBeMGTVRNZWoBh1-rr"
ID_MONOCRATICA = "AZGBeMCJVRNZWoBh1-rd"
ID_INEXISTENTE = "AZYsPDrYEuDQsCBjfIGx"

URL = "https://pje-jurisprudencia.tjpb.jus.br/api/jurisprudencia/view/"


def documento(nome: str) -> dict[str, Any]:
    """O sample ``cjsg/documento_<nome>.json``, a resposta da API."""
    dados: dict[str, Any] = json.loads(load_sample("tjpb", f"cjsg/documento_{nome}.json"))
    return dados


def registrar(id_documento: str, corpo: dict[str, Any] | None = None) -> None:
    """A rota do inteiro teor para o ``id_documento``, com o acórdão do sample ou outro corpo."""
    responses.add(
        responses.GET,
        f"{URL}{id_documento}",
        json=documento("acordao") if corpo is None else corpo,
    )


def tabela(*ids: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(ids))], "id_documento": list(ids)}, dtype=object)
