"""Parse raw results from the TJRO jurisprudence search (Elasticsearch)."""
import pandas as pd

from juscraper.core.parse_utils import coerce_date_columns, html_para_texto
from juscraper.utils.cnj import format_cnj

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "tipo", "classe", "orgao_julgador", "orgao_julgador_colegiado",
    "relator", "assunto", "data_julgamento", "data_publicacao", "ementa",
    "grau_jurisdicao", "sistema_origem", "id_documento",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Extract relevant data from the raw TJRO Elasticsearch responses.

    Returns a DataFrame with the decisions. ``id_documento`` e o ``_id`` do
    documento no indice, a unica coluna que distingue as linhas de uma decisao
    que o portal indexou duas vezes.

    Args:
        resultados_brutos: List of raw JSON responses from the TJRO API.
    """
    registros = []
    for response in resultados_brutos:
        hits = response.get("hits", {}).get("hits", [])
        for hit in hits:
            source = hit.get("_source", {})
            registros.append({
                "processo": source.get("nr_processo"),
                "tipo": source.get("tipo"),
                "classe": source.get("ds_classe_judicial"),
                "orgao_julgador": source.get("ds_orgao_julgador"),
                "orgao_julgador_colegiado": source.get("ds_orgao_julgador_colegiado"),
                "relator": source.get("ds_nome"),
                "assunto": source.get("ds_assunto_trf"),
                "data_julgamento": source.get("dtjulgamento"),
                "data_publicacao": source.get("dtpublicacao"),
                "grau_jurisdicao": source.get("grau_jurisdicao"),
                "sistema_origem": source.get("sistema_origem"),
                "ementa": html_para_texto(source.get("ds_modelo_documento")),
                # Chave do documento no índice. O portal indexa algumas decisões duas
                # vezes, com conteúdo igual: só esta coluna distingue as linhas.
                "id_documento": hit.get("_id"),
            })

    df = pd.DataFrame(registros, columns=_COLUNAS)
    coerce_date_columns(df, ["data_julgamento", "data_publicacao"])
    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))
    return df
