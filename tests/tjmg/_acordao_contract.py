"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""
import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjmg.acordao import INTEIRO_TEOR_URL
from tests._helpers import load_sample_bytes

# O primeiro acórdão de ``cjsg/results_normal_page_01.html``, o de ``cjsg/espelho_acordao.html``.
ID_ACORDAO = "24-1-0-506095-1-0"
PDF = load_sample_bytes("tjmg", "inteiro_teor/acordao.pdf")


def registrar(id_acordao: str, corpo: bytes = PDF) -> None:
    """A rota do botão "Inteiro Teor PDF" para o ``id_acordao``, com o PDF do sample ou outro corpo."""
    ano, codigo, origem, numero, sequencial, sequencial_acordao = id_acordao.split("-")
    responses.add(
        responses.GET,
        INTEIRO_TEOR_URL,
        body=corpo,
        content_type="application/pdf" if corpo.startswith(b"%PDF-") else "text/html",
        match=[
            query_param_matcher({
                "inteiroTeor": "true",
                "ano": ano,
                "ttriCodigo": codigo,
                "codigoOrigem": origem,
                "numero": numero,
                "sequencial": sequencial,
                "sequencialAcordao": sequencial_acordao,
            })
        ],
    )


def tabela(*chaves: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(chaves))], "id_acordao": list(chaves)}, dtype=object)
