"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""

import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjsc.download import CONTROLADOR_URL
from tests._helpers import load_sample_bytes

ID_ACORDAO = "311794489839833339396464485527"
ID_ANTIGO = "3594930"
ACAO_DO_EPROC = "jurisprudencia@jurisprudencia/download_inteiro_teor"
ACAO_ANTERIOR = "tj_sc@jurisprudenciaInteiroTeor/inteiroTeor"


def documento(nome: str) -> bytes:
    """O sample ``cjsg/documento_<nome>.html``."""
    return load_sample_bytes("tjsc", f"cjsg/documento_{nome}.html")


def registrar(id_jurisprudencia: str, corpo: bytes | None = None, acao: str = ACAO_DO_EPROC) -> None:
    """A rota ``acao`` para o ``id_jurisprudencia``, com o acórdão do sample ou outro corpo."""
    responses.add(
        responses.GET,
        CONTROLADOR_URL,
        body=documento("acordao") if corpo is None else corpo,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_matcher({"acao": acao, "id_jurisprudencia": id_jurisprudencia})],
    )


def tabela(*ids: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(ids))], "id_jurisprudencia": list(ids)}, dtype=object)
