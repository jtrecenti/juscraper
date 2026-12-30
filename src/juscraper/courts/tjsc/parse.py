"""Lê o HTML da pesquisa de jurisprudência do TJSC."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import sem_acento
from juscraper.core.html import HtmlElement
from juscraper.core.tabelas import coerce_br_date_columns, colunas_na_ordem, esvaziar_data_ausente
from juscraper.courts._eproc.parse import (
    avisar_campos_vazios,
    id_do_resultado,
    ler_campos,
    resultados,
    tipo_do_resultado,
)

from .schemas import instancia_do_tipo, tipo_da_decisao

_FIELD_MAP = {
    "PROCESSO": "processo",
    "UF": "uf",
    "ORGAO JULGADOR": "orgao_julgador",
    "DATA DO JULGAMENTO": "data_julgamento",
    "DATA DA PUBLICACAO": "data_publicacao",
    "RELATOR": "relator",
    "RELATORA": "relator",
    # Nas sentenças, nos despachos e nos termos de audiência do primeiro grau.
    "MAGISTRADO": "relator",
    "MAGISTRADA": "relator",
    "EMENTA": "ementa",
    "DECISAO": "decisao",
}

_CAMPOS_TEXTO_LONGO = frozenset({"ementa", "decisao"})


def _resolve_field(label: str) -> str | None:
    """O campo do rótulo, sem acento, pelo nome exato ou por parte dele."""
    normalized_label = sem_acento(label)
    direct_match = _FIELD_MAP.get(normalized_label)
    if direct_match:
        return direct_match

    for field_label, field_key in _FIELD_MAP.items():
        if field_label in normalized_label:
            return field_key
    return None


def _parse_result_item(item: HtmlElement) -> dict[str, str]:
    """Os campos de um ``div.resultadoItem``; o que só tem a ``decisao`` a repete em ``ementa``."""
    campos = ler_campos(item, _resolve_field, _CAMPOS_TEXTO_LONGO)
    if "decisao" in campos:
        campos.setdefault("ementa", campos["decisao"])
    return campos


def _id_e_tipo(item: HtmlElement) -> dict[str, str | None]:
    """O código do documento, o tipo e a instância."""
    tipo = tipo_do_resultado(item)
    return {
        "id_jurisprudencia": id_do_resultado(item),
        "tipo_documento": tipo,
        "instancia": instancia_do_tipo(tipo),
        "tipo_decisao": tipo_da_decisao(tipo),
    }


#: Como o portal grava a data de julgamento que falta: 01/01/1900, o "zero" de data do SQL Server.
#: Em 20/12/2026, sem termo, 29 decisões tinham esse dia, de turmas recursais (criadas nos anos
#: 1990) e de processos de 2009 a 2013; nenhuma tinha 30/12/1899, 01/01/1970 ou 01/01/0001, e a
#: publicação dessas decisões vinha vazia.
DATA_AUSENTE = date(1900, 1, 1)

# Colunas da busca sem resultado, as mesmas da busca com resultados. Com
# resultados, as colunas saem dos rótulos que cada decisão traz.
_PRINCIPAIS = ["processo", "classe", "orgao_julgador", "relator", "data_julgamento", "data_publicacao", "ementa"]
_DO_DOCUMENTO = ["id_jurisprudencia", "tipo_documento", "instancia", "tipo_decisao"]
_COLUNAS = [*_PRINCIPAIS, "uf", "decisao", *_DO_DOCUMENTO]


def cjsg_parse_manager(resultados_brutos: Iterable[str]) -> pd.DataFrame:
    """Uma linha por decisão das páginas HTML.

    As datas vêm vazias quando o portal grava 01/01/1900 (:data:`DATA_AUSENTE`).

    Args:
        resultados_brutos: Páginas HTML, uma string por página.
    """
    registros = []
    for item in resultados(resultados_brutos):
        registro = _parse_result_item(item)
        if registro and ("ementa" in registro or "processo" in registro):
            registros.append({**registro, **_id_e_tipo(item)})

    avisar_campos_vazios("TJSC cjsg", registros)

    if not registros:
        return pd.DataFrame(columns=_COLUNAS)
    df = pd.DataFrame(registros)

    esvaziar_data_ausente(df, ["data_julgamento", "data_publicacao"], DATA_AUSENTE)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    return colunas_na_ordem(df, _PRINCIPAIS, _DO_DOCUMENTO)
