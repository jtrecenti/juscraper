"""O que outros testes usam de ``test_baixar_acordaos_contract.py``, fora dele para não os acoplar."""
import pandas as pd
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.tjgo.turnstile import SEARCH_URL
from tests._helpers import load_sample_bytes, params_enviados

# Os três primeiros resultados de ``cjsg/results_normal_page_01.html``.
IDS = ("591273812", "591244821", "591189730")
PDF = load_sample_bytes("tjgo", "inteiro_teor/acordao.pdf")
RECUSADO = load_sample_bytes("tjgo", "inteiro_teor/recusado.html")


def registrar(id_arquivo: str, corpo: bytes = PDF, *, token: str = "") -> None:
    """A resposta do Projudi ao ``id_arquivo`` pedido com o ``token``; vazio, na sessão que listou o arquivo."""
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=corpo,
        content_type="application/pdf" if corpo.startswith(b"%PDF-") else "text/html; charset=iso-8859-1",
        match=[
            query_param_matcher({"PaginaAtual": "1", "Id_Arquivo": id_arquivo, "g-recaptcha-response": token})
        ],
    )


def pedidos() -> list[tuple[str, str]]:
    """``(id_arquivo, token)`` de cada POST de inteiro teor, na ordem."""
    params = [params_enviados(chamada.request) for chamada in responses.calls]
    return [(str(p["Id_Arquivo"]), str(p["g-recaptcha-response"])) for p in params if "Id_Arquivo" in p]


def tabela(*ids: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(ids))], "id_arquivo": list(ids)}, dtype=object)
