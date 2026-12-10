"""Parse raw results from the TJAP jurisprudence search (Tucujuris)."""
import pandas as pd

from juscraper.core.parse_utils import coerce_date_columns, html_para_texto

from .download import _raise_for_error_envelope

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "numero_acordao", "classe", "relator", "lotacao", "comarca", "votacao",
    "data_julgamento", "data_publicacao", "ementa", "id", "identificador",
    "data_registro",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Extract relevant data from the raw TJAP API responses.

    Returns a DataFrame with the decisions.

    Args:
        resultados_brutos: List of raw JSON responses from the TJAP API.

    Raises:
        TJAPSecurityCheckError: Uma resposta é o envelope da verificação de
            segurança (Turnstile), como no download.
        TJAPApiError: Uma resposta é outro envelope de erro, como a recusa
            da busca sem critério; o envelope da busca vazia não conta.
    """
    registros = []
    for response in resultados_brutos:
        _raise_for_error_envelope(response)
        items = response.get("dados", [])
        if not isinstance(items, list):
            continue
        for item in items:
            registro = {
                "id": item.get("id"),
                "identificador": item.get("identificador"),
                "processo": item.get("numeroano"),
                "numero_acordao": item.get("numeroacordao"),
                "classe": item.get("classe"),
                "relator": item.get("nomerelator"),
                "lotacao": item.get("lotacao"),
                "comarca": item.get("comarca"),
                "votacao": item.get("votacao"),
                "data_julgamento": item.get("datajulgamento"),
                "data_publicacao": item.get("datapublicacao"),
                "data_registro": item.get("dataregistro"),
                "ementa": html_para_texto(item.get("ementa")),
            }
            registros.append(registro)

    df = pd.DataFrame(registros, columns=_COLUNAS)
    coerce_date_columns(df, ["data_julgamento", "data_publicacao", "data_registro"])
    return df
