"""Funções de análise dos resultados de pesquisa de jurisprudência do TJMT."""

from __future__ import annotations

from datetime import date
from typing import cast

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, html_para_texto
from juscraper.core.tabelas import coerce_iso_date_and_datetime_columns, esvaziar_data_ausente
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao, instancia_do_orgao

#: Como a API grava a data que falta: 01/01/0001, o mínimo de data do .NET (``"0001-01-01T00:00:00"``).
#: Em 29/11/2026, 2.620 decisões monocráticas sem termo vinham assim em ``dataPublicacao``; em
#: 20/12/2026, a busca de monocráticas publicadas em 01/01/0001 trazia decisões julgadas de 2020 a 2021.
DATA_AUSENTE = date(1, 1, 1)

CJSG_COLUMNS = (
    "id",
    "tipo",
    "tipo_decisao",
    "ementa",
    "inteiro_teor",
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
    "data_hora_julgamento",
    "data_hora_publicacao",
    "instancia",
    "origem",
    "julgamento",
    "uuid",
)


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


def _inteiro_teor(item: dict, ementa: str | None) -> str | None:
    """O texto inteiro: ``documento``, que só os acórdãos trazem; nas monocráticas, a ``ementa``, a decisão inteira.

    Nas amostras e nas sondagens de 24/12/2026, nenhuma monocrática trouxe ``documento``.
    """
    documento = campo_de_texto(item, "documento", item.get("numeroUnicoFormatado"))
    texto = html_para_texto(documento, preservar_quebras=True)
    if not texto and item.get("tipo") == "DecisaoMonocratica":
        texto = ementa
    return texto or None


def _instancia(da_api: object, orgao: object) -> Instancia | None:
    """De quem é a decisão. A API marca "Recursal" só parte das turmas; as do PJe vêm "Segunda", como as câmaras."""
    return "turma_recursal" if da_api == "Recursal" else instancia_do_orgao(orgao)


def com_instancia(tabela: pd.DataFrame) -> pd.DataFrame:
    """A tabela com os valores de hoje também nas páginas que a pasta da 0.7.0 guardou com os da API."""
    antigas = tabela["instancia"].isin(["Segunda", "Recursal"])
    if not antigas.any():
        return tabela
    pares = zip(antigas, tabela["instancia"], tabela["orgao_julgador"], strict=True)
    valores = [_instancia(valor, orgao) if antiga else valor for antiga, valor, orgao in pares]
    return tabela.assign(instancia=pd.Series(valores, index=tabela.index, dtype=object))


_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {"Acordao": "acordao", "DecisaoMonocratica": "monocratica"}


def _mapear_resultado(item: dict) -> dict:
    conteudo = campo_de_texto(item, "conteudo", item.get("numeroUnicoFormatado"))
    ementa = html_para_texto(conteudo or "", preservar_quebras=True)
    return {
        "id": item.get("idDocumento"),
        "tipo": item.get("tipo"),
        "tipo_decisao": _TIPO_DO_ROTULO.get(item.get("tipo")),
        "ementa": ementa,
        "inteiro_teor": _inteiro_teor(item, ementa),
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
        # O mesmo texto: :func:`cjsg_tabela` lê o dia de ``data_*`` e a data com a hora daqui.
        "data_hora_julgamento": item.get("dataJulgamento"),
        "data_hora_publicacao": item.get("dataPublicacao"),
        "instancia": _instancia(item.get("instancia"), item.get("nomeCamara")),
        "origem": item.get("origem"),
        "julgamento": item.get("descricaoJulgamento"),
        "uuid": item.get("id"),
    }


def cjsg_parse(resultados_brutos: list) -> list[dict]:
    """Extrai registros estruturados das respostas brutas da API do TJMT.

    A resposta da API já traz o tipo de cada documento: a leitura é a mesma para
    acórdãos e decisões monocráticas.

    Args:
        resultados_brutos: Lista de dicionários JSON brutos, um por página.

    Returns:
        Lista de dicionários planos prontos para ``pd.DataFrame``.
    """
    registros = []
    for page_data in resultados_brutos:
        if not isinstance(page_data, dict):
            raise TypeError("Resposta do TJMT deve ser um objeto JSON.")
        for item in _extrair_resultados(page_data):
            if not isinstance(item, dict):
                raise TypeError("Resultado do TJMT deve ser um objeto JSON.")
            registros.append(_mapear_resultado(item))
    return registros


def cjsg_tabela(resultados_brutos: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``: :func:`cjsg_parse` nas colunas de ``CJSG_COLUMNS``, com as datas convertidas.

    A API grava a data em ISO, com ou sem a hora e o fuso (``2025-03-18T07:29:36.491``,
    ``2017-07-19T00:00:00-04:00``): o dia sai em ``data_*`` (``date``), e a data com a
    hora, sem fuso, em ``data_hora_*`` (``datetime``). Sem fuso, como escrita; com
    fuso, no horário de Brasília (a meia-noite de Cuiabá, ``-04:00``, é 01:00). A data gravada
    como :data:`DATA_AUSENTE` sai vazia, como a que veio ``null``.
    """
    tabela = pd.DataFrame(cjsg_parse(resultados_brutos), columns=CJSG_COLUMNS)
    esvaziar_data_ausente(tabela, ["data_julgamento", "data_publicacao"], DATA_AUSENTE)
    return coerce_iso_date_and_datetime_columns(tabela, ["data_julgamento", "data_publicacao"])
