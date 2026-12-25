"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""

import pandas as pd
import responses

from tests._helpers import load_sample_bytes

ID_ACORDAO = "33715097"
ID_TERMINATIVA = "38286140"
ID_INEXISTENTE = "999999999"


def url(id_documento: str) -> str:
    return f"https://jurisprudencia.tjpi.jus.br/jurisprudences/{id_documento}/public"


def documento(nome: str) -> bytes:
    """O sample ``cjsg/documento_<nome>.html``."""
    return load_sample_bytes("tjpi", f"cjsg/documento_{nome}.html")


def registrar(id_documento: str, corpo: bytes | None = None, status: int = 200) -> None:
    """A página do ``id_documento``, com o acórdão do sample ou outro corpo."""
    responses.add(
        responses.GET,
        url(id_documento),
        body=documento("acordao") if corpo is None else corpo,
        status=status,
        content_type="text/html; charset=utf-8",
    )


def tabela(*ids: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(ids))], "id_documento": list(ids)}, dtype=object)
