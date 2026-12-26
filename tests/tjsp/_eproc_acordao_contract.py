"""O que outros testes usam de ``test_eproc_acordao_contract.py``, fora dele para não os acoplar."""
from __future__ import annotations

import pandas as pd
import responses

from juscraper.courts.tjsp.eproc.acordao import URL_DO_DOCUMENTO
from tests._helpers import load_sample_bytes

ID_ACORDAO = "611797019274600030661166890086"
ID_COLEGIO = "611796411063894319447375287437"


def documento(nome: str) -> bytes:
    """O sample ``cjsg/eproc_documento_<nome>.html``."""
    return load_sample_bytes("tjsp", f"cjsg/eproc_documento_{nome}.html")


def registrar(id_jurisprudencia: str, corpo: bytes | None = None, status: int = 200) -> None:
    """A rota do inteiro teor para o ``id_jurisprudencia``, com o acórdão do sample ou outro corpo."""
    responses.add(
        responses.GET,
        f"{URL_DO_DOCUMENTO}{id_jurisprudencia}",
        body=documento("acordao") if corpo is None else corpo,
        status=status,
        content_type="text/html; charset=ISO-8859-1",
    )


def tabela(*ids: object) -> pd.DataFrame:
    """Linhas do eproc, como as do ``cjsg`` com ``fonte="eproc"``."""
    return pd.DataFrame(
        {"processo": [f"p{i}" for i in range(len(ids))], "id_jurisprudencia": list(ids), "fonte": "eproc"}, dtype=object
    )
