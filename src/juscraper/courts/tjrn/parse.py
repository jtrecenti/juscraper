"""Parse raw results from the TJRN jurisprudence search (Elasticsearch)."""
from datetime import date

import pandas as pd

from juscraper.core.parse_utils import coerce_date_columns, esvaziar_data_ausente, html_para_texto
from juscraper.utils.cnj import format_cnj

#: Como o índice grava a data que falta nas decisões vindas do SAJ: 30/12/1899, o "zero" de data do
#: Delphi e do OLE, em ``dt_assinatura_teor``, ``dt_assinatura_ementa`` e ``dt_publicacao`` ao mesmo
#: tempo. Em 20/12/2026, sem termo, 388 decisões do SAJ tinham esse dia, todas de processos de 2012 em
#: diante; nenhuma tinha 01/01/1970, 01/01/1900 ou 01/01/0001.
DATA_AUSENTE = date(1899, 12, 30)

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "classe", "orgao_julgador", "colegiado",
    "relator", "tipo_decisao", "data_julgamento", "data_publicacao",
    "ementa", "sistema", "sigiloso",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Extract relevant data from the raw TJRN Elasticsearch responses.

    Returns a DataFrame with the decisions. ``data_julgamento`` e
    ``data_publicacao`` vêm vazias (``NaT``) quando o índice não tem a data,
    gravada por ele como 30/12/1899 (:data:`DATA_AUSENTE`).

    Args:
        resultados_brutos: List of raw JSON responses from the TJRN API.
    """
    registros = []
    for response in resultados_brutos:
        hits = response.get("hits", {}).get("hits", [])
        for hit in hits:
            source = hit.get("_source", {})
            registros.append({
                "processo": source.get("numero_processo"),
                "classe": source.get("classe_judicial"),
                "orgao_julgador": source.get("orgao_julgador"),
                "colegiado": source.get("colegiado"),
                "relator": source.get("magistrado"),
                "tipo_decisao": source.get("tipo_teor"),
                "data_julgamento": (
                    source.get("dt_assinatura_teor")
                    or source.get("dt_assinatura_ementa")
                ),
                "data_publicacao": source.get("dt_publicacao"),
                "sistema": source.get("sistema"),
                "sigiloso": source.get("sigiloso"),
                "ementa": html_para_texto(source.get("ementa")),
            })

    df = pd.DataFrame(registros, columns=_COLUNAS)
    if df.empty:
        return df

    esvaziar_data_ausente(df, ["data_julgamento", "data_publicacao"], DATA_AUSENTE)
    coerce_date_columns(df, ["data_julgamento", "data_publicacao"])

    if "processo" in df.columns:
        df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))

    return df
