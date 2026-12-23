"""Lê as respostas da pesquisa de jurisprudência do TJRO."""
import pandas as pd

from juscraper.common.cnj import format_cnj
from juscraper.common.texto import html_para_texto
from juscraper.core.tabelas import coerce_iso_date_columns

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "tipo", "classe", "orgao_julgador", "orgao_julgador_colegiado",
    "relator", "assunto", "data_julgamento", "data_publicacao", "ementa",
    "grau_jurisdicao", "sistema_origem", "id_documento",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por documento das respostas JSON da API.

    Args:
        resultados_brutos: Respostas JSON, uma por página.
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
    coerce_iso_date_columns(df, ["data_julgamento", "data_publicacao"], com_hora=True)
    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))
    return df
