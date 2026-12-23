"""Funções de análise dos resultados de pesquisa de jurisprudência do TJMT."""
import re
from datetime import date
from typing import cast

import pandas as pd

from juscraper.common.texto import html_para_texto
from juscraper.core.tabelas import esvaziar_data_ausente

_TIMESTAMP_TJMT = re.compile(r"(?:19|20)\d{2}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?", re.ASCII)

#: Como a API grava a data que falta: 01/01/0001, o mínimo de data do .NET (``"0001-01-01T00:00:00"``).
#: Em 29/11/2026, 2.620 decisões monocráticas sem termo vinham assim em ``dataPublicacao``; em
#: 20/12/2026, a busca de monocráticas publicadas em 01/01/0001 trazia decisões julgadas de 2020 a 2021.
DATA_AUSENTE = date(1, 1, 1)

CJSG_COLUMNS = (
    "id",
    "tipo",
    "ementa",
    "observacao",
    "processo",
    "classe",
    "assunto",
    "tipo_acao",
    "tipo_processo",
    "relator",
    "redator_designado",
    "orgao_julgador",
    "sigla_classe_feito",
    "data_julgamento",
    "data_publicacao",
    "instancia",
    "origem",
    "julgamento",
    "uuid",
)


def _coerce_tjmt_date(value: object) -> date | None:
    """Lê o dia civil sem inferir o formato a cada timestamp ISO do portal.

    Nos demais formatos ou fora de 1900–2099, mantém a conversão
    anterior, inclusive os limites de datas de cada versão do pandas.
    """
    try:
        if isinstance(value, str) and _TIMESTAMP_TJMT.fullmatch(value):
            return pd.Timestamp(value).date()
        # Os stubs do pandas não aceitam ``object``; em execução, o que não é data vira NaT ou TypeError.
        parsed = pd.to_datetime(value, errors="coerce")  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return None
    if pd.isna(parsed):
        return None
    return cast("date", parsed.date())


def _extrair_resultados(page_data: dict) -> list[dict]:
    if page_data.get("success") is not True:
        raise ValueError("Resposta do TJMT indica falha na pesquisa.")
    if page_data.get("errorMessage") is not None:
        raise ValueError("Resposta do TJMT contém uma mensagem de erro.")
    value = page_data.get("value")
    if not isinstance(value, dict):
        raise TypeError("Resposta do TJMT não contém value como objeto JSON.")
    if not isinstance(value.get("resultados"), list):
        raise TypeError("Resposta do TJMT não contém value.resultados como lista.")
    return cast("list[dict]", value["resultados"])


def _mapear_resultado(item: dict) -> dict:
    return {
        "id": item.get("idDocumento"),
        "tipo": item.get("tipo"),
        "ementa": html_para_texto(item.get("conteudo") or "", preservar_quebras=True),
        "observacao": item.get("observacao"),
        "processo": item.get("numeroUnicoFormatado"),
        "classe": item.get("nomeClasse"),
        "assunto": item.get("assunto"),
        "tipo_acao": item.get("tipoAcao"),
        "tipo_processo": item.get("tipoProcesso"),
        "relator": item.get("nomeRelator"),
        "redator_designado": item.get("nomeRedatorDesignado"),
        "orgao_julgador": item.get("nomeCamara"),
        "sigla_classe_feito": None,
        "data_julgamento": item.get("dataJulgamento"),
        "data_publicacao": item.get("dataPublicacao"),
        "instancia": item.get("instancia"),
        "origem": item.get("origem"),
        "julgamento": item.get("descricaoJulgamento"),
        "uuid": item.get("id"),
    }


def cjsg_parse(resultados_brutos: list, tipo_consulta: str = "Acordao") -> list[dict]:
    """Extrai registros estruturados das respostas brutas da API do TJMT.

    Args:
        resultados_brutos: Lista de dicionários JSON brutos, um por página.
        tipo_consulta: ``"Acordao"`` ou ``"DecisaoMonocratica"``. Não altera
            o resultado: a resposta da API já traz o tipo de cada documento.

    Returns:
        Lista de dicionários planos prontos para ``pd.DataFrame``.
    """
    _ = tipo_consulta
    registros = []
    for page_data in resultados_brutos:
        if not isinstance(page_data, dict):
            raise TypeError("Resposta do TJMT deve ser um objeto JSON.")
        for item in _extrair_resultados(page_data):
            if not isinstance(item, dict):
                raise TypeError("Resultado do TJMT deve ser um objeto JSON.")
            registros.append(_mapear_resultado(item))
    return registros


def cjsg_tabela(resultados_brutos: list, tipo_consulta: str = "Acordao") -> pd.DataFrame:
    """O DataFrame do ``cjsg``: :func:`cjsg_parse` nas colunas de ``CJSG_COLUMNS``, com as datas convertidas.

    A data gravada como :data:`DATA_AUSENTE` sai vazia, como a que veio ``null``.
    """
    tabela = pd.DataFrame(cjsg_parse(resultados_brutos, tipo_consulta=tipo_consulta), columns=CJSG_COLUMNS)
    return coerce_tjmt_date_columns(esvaziar_data_ausente(tabela, ["data_julgamento", "data_publicacao"], DATA_AUSENTE))


def coerce_tjmt_date_columns(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Converte datas do TJMT individualmente, preservando o dia civil."""
    for column in ("data_julgamento", "data_publicacao"):
        if column in dataframe.columns:
            dataframe[column] = dataframe[column].map(_coerce_tjmt_date)
    return dataframe
