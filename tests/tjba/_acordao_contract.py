"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""

import pandas as pd
import responses

from juscraper.courts.tjba.acordao import INTEIRO_TEOR_URL
from tests._helpers import load_sample_bytes

HASH_PJE = "d564449a-8d42-3a18-aede-2112a7559e7a"
HASH_PROJUDI = "0302ca2c-71b9-3f29-bb3e-ded801720fea"


def documento(nome: str) -> bytes:
    """O sample ``cjsg/documento_<nome>.html``."""
    return load_sample_bytes("tjba", f"cjsg/documento_{nome}.html")


def registrar(hash_: str, corpo: bytes | None = None, *, status: int = 200, content_type: str = "text/html") -> None:
    """A rota do ``hash_``, com o acórdão do PJe do sample ou outro corpo."""
    responses.add(
        responses.GET,
        f"{INTEIRO_TEOR_URL}{hash_}",
        body=documento("pje") if corpo is None else corpo,
        status=status,
        content_type=content_type,
    )


def tabela(*hashes: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(hashes))], "hash": list(hashes)}, dtype=object)
