"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""
import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjrj.acordao import INTEIRO_TEOR_URL
from tests._helpers import load_sample_bytes

# O acórdão e a primeira monocrática de ``cjsg/xhr_page_01.json``.
ACORDAO = "0004CE35C2DDCD1C61C6476F3D33D9B16F9BC5175D1C4536"
MONOCRATICA = "00045E578F122AC9E2ECEEB690FB226B5F50C51819294406"
PDF = load_sample_bytes("tjrj", "inteiro_teor/acordao.pdf")


def registrar(arq_ged: str, corpo: bytes = PDF, status: int = 200) -> None:
    """O ``gedcacheweb`` da chave, com o PDF do sample ou outro corpo."""
    responses.add(
        responses.GET,
        INTEIRO_TEOR_URL,
        body=corpo,
        status=status,
        content_type="application/pdf" if corpo.startswith(b"%PDF-") else "text/html; charset=utf-8",
        match=[query_param_matcher({"UZIP": "1", "GEDID": arq_ged})],
    )


def tabela(*chaves: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(chaves))], "arq_ged": list(chaves)})
