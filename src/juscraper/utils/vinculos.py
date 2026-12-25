"""A tabela de ``vinculos``: o que liga um processo aos recursos, cumprimentos de sentença e outros dele.

Cada família lê os vínculos nas páginas do seu portal e monta as linhas com as funções daqui, que dão a mesma
tabela (:class:`~juscraper.schemas.consulta.OutputVinculos`) em todos os tribunais. Nada é inferido por
semelhança de partes ou de assunto: a linha ``vinculado`` só existe quando a fonte aponta o outro processo.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

import pandas as pd

from juscraper.common.texto import chave_de_comparacao
from juscraper.core.failures import linha_com_colunas
from juscraper.core.tabelas import coerce_br_date_columns, esvaziar_data_ausente
from juscraper.schemas.consulta import OutputVinculos

COLUNAS_VINCULOS: tuple[str, ...] = tuple(OutputVinculos.model_fields)

CLASSES_DE_CUMPRIMENTO: frozenset[str] = frozenset({
    "cumprimento de sentenca",
    "cumprimento de sentenca contra a fazenda publica",
    "cumprimento de sentenca de obrigacao de prestar alimentos",
    "cumprimento provisorio de decisao",
    "cumprimento provisorio de sentenca",
    "cumprimento provisorio de sentenca de obrigacao de prestar alimentos",
})
"""As classes que saem com ``tipo`` ``cumprimento``, sem acento e em minúsculas."""

CLASSES_DE_RECURSO: frozenset[str] = frozenset({
    "agravo de execucao penal",
    "agravo de instrumento",
    "agravo de instrumento em recurso especial",
    "agravo de instrumento em recurso extraordinario",
    "agravo em execucao penal",
    "agravo em recurso especial",
    "agravo em recurso extraordinario",
    "agravo interno",
    "agravo interno civel",
    "agravo interno criminal",
    "agravo regimental",
    "agravo regimental civel",
    "agravo regimental criminal",
    "apelacao",
    "apelacao / remessa necessaria",
    "apelacao civel",
    "apelacao criminal",
    "embargos de declaracao",
    "embargos de declaracao civel",
    "embargos de declaracao criminal",
    "embargos de divergencia",
    "embargos infringentes",
    "embargos infringentes e de nulidade",
    "recurso em sentido estrito",
    "recurso especial",
    "recurso extraordinario",
    "recurso inominado",
    "recurso inominado civel",
    "recurso ordinario",
})
"""As classes que saem com ``tipo`` ``recurso``, sem acento e em minúsculas."""

_NUMERO_DO_INCIDENTE = re.compile(r"\s*-\s*\d+$")


def tipo_da_classe(classe: str | None) -> str:
    """``cumprimento``, ``recurso`` ou ``outro``, só pelo nome da classe, sem o número do incidente ("- 50000").

    As listas são fechadas: a classe fora delas, e o vínculo de que a fonte não diz a classe, saem ``outro``.
    """
    nome = chave_de_comparacao(_NUMERO_DO_INCIDENTE.sub("", classe or ""))
    if nome in CLASSES_DE_CUMPRIMENTO:
        return "cumprimento"
    return "recurso" if nome in CLASSES_DE_RECURSO else "outro"


def linhas_do_processo(consulta: dict[str, Any], vinculos: list[dict[str, Any]], *, sem_vinculo: bool) -> list[dict]:
    """As linhas de um processo numa fonte: uma por vínculo ou, sem nenhum, a que diz se a fonte o informa.

    Args:
        consulta: ``id_cnj``, ``tribunal`` e ``fonte`` da consulta.
        vinculos: As colunas do outro processo de cada vínculo, na ordem de preferência: o processo que a
            fonte cita de novo (o mesmo ``id_vinculado`` ou, sem ele, o mesmo número) fica com a primeira.
        sem_vinculo: A fonte declara que não há vínculo.
    """
    if not vinculos:
        return [{**consulta, "situacao": "sem_vinculo" if sem_vinculo else "nao_informado"}]
    return [
        {**consulta, "situacao": "vinculado", "tipo": tipo_da_classe(vinculo.get("classe")), **vinculo}
        for vinculo in _sem_citacao_repetida(vinculos)
    ]


def _sem_citacao_repetida(vinculos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os ``vinculos`` sem o processo já citado antes.

    O que foi citado antes só pelo número recebe da citação com código as colunas que não tinha.
    """
    codigos: set[str] = set()
    numeros: set[str] = set()
    sem_codigo: dict[str, dict[str, Any]] = {}
    unicos = []
    for vinculo in map(dict, vinculos):
        codigo, numero = vinculo.get("id_vinculado"), vinculo.get("processo_vinculado")
        if codigo in codigos if codigo else numero in numeros:
            continue
        codigos.update([codigo] if codigo else [])
        numeros.update([numero] if numero else [])
        if codigo and numero in sem_codigo:
            anterior = sem_codigo.pop(numero)
            anterior.update({**vinculo, **anterior})
            continue
        if numero and not codigo:
            sem_codigo[numero] = vinculo
        unicos.append(vinculo)
    return unicos


def tabela_de_vinculos(linhas: list[dict[str, Any]], data_ausente: date | None = None) -> pd.DataFrame:
    """As ``linhas`` com todas as :data:`COLUNAS_VINCULOS`, na ordem, e a ``data`` (``DD/MM/AAAA``) em ``date``."""
    # Em ``object``: a célula vazia fica ``None``, e não ``NaN``.
    dados = pd.DataFrame(
        [linha_com_colunas(linha, COLUNAS_VINCULOS) for linha in linhas],
        columns=list(COLUNAS_VINCULOS),
        dtype=object,
    )
    if data_ausente is not None:
        esvaziar_data_ausente(dados, ["data"], data_ausente)
    return coerce_br_date_columns(dados, ["data"])
