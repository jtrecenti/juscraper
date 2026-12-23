"""Lê as respostas da pesquisa de jurisprudência do TJRN."""
from datetime import date

import pandas as pd

from juscraper.common.cnj import format_cnj
from juscraper.common.datas import e_data_ausente
from juscraper.common.texto import html_para_texto
from juscraper.core.tabelas import coerce_date_columns, esvaziar_data_ausente

#: Como o índice grava a data que falta nas decisões vindas do SAJ: 30/12/1899, o "zero" de data do
#: Delphi e do OLE, em ``dt_assinatura_teor``, ``dt_assinatura_ementa`` e ``dt_publicacao`` ao mesmo
#: tempo. Em 20/12/2026, sem termo, 388 decisões do SAJ tinham esse dia, todas de processos de 2012 em
#: diante; nenhuma tinha 01/01/1970, 01/01/1900 ou 01/01/0001.
DATA_AUSENTE = date(1899, 12, 30)

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "classe", "orgao_julgador", "colegiado",
    "relator", "tipo_decisao", "data_julgamento", "data_publicacao",
    "ementa", "inteiro_teor", "sistema", "sigiloso",
]


def _data_julgamento(source: dict) -> object:
    """A assinatura do teor ou, sem ela, a da ementa; a que vem como :data:`DATA_AUSENTE` conta como ausente."""
    datas = (source.get("dt_assinatura_teor"), source.get("dt_assinatura_ementa"))
    return next((data for data in datas if data and not e_data_ausente(data, DATA_AUSENTE)), None)


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das respostas JSON da API.

    As datas vêm vazias quando o índice grava 30/12/1899 (:data:`DATA_AUSENTE`).

    Args:
        resultados_brutos: Respostas JSON, uma por página.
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
                "data_julgamento": _data_julgamento(source),
                "data_publicacao": source.get("dt_publicacao"),
                "sistema": source.get("sistema"),
                "sigiloso": source.get("sigiloso"),
                "ementa": html_para_texto(source.get("ementa")),
                "inteiro_teor": html_para_texto(source.get("inteiro_teor")),
            })

    df = pd.DataFrame(registros, columns=_COLUNAS)
    if df.empty:
        return df

    esvaziar_data_ausente(df, ["data_publicacao"], DATA_AUSENTE)
    coerce_date_columns(df, ["data_julgamento", "data_publicacao"])

    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))

    return df
