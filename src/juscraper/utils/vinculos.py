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
from juscraper.core.failures import COLUNA_MOTIVO_FALHA, linha_com_colunas
from juscraper.core.tabelas import coerce_br_date_columns, esvaziar_data_ausente
from juscraper.schemas.consulta import OutputVinculos

COLUNAS_VINCULOS: tuple[str, ...] = tuple(OutputVinculos.model_fields)

CLASSES_DE_CUMPRIMENTO: frozenset[str] = frozenset({
    "cumprimento de sentenca",
    "cumprimento de sentenca contra a fazenda publica",
    "cumprimento de sentenca de acoes coletivas",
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
    "apelacao / reexame necessario",
    "apelacao / remessa necessaria",
    "apelacao civel",
    "apelacao criminal",
    "embargos de declaracao",
    "embargos de declaracao civel",
    "embargos de declaracao criminal",
    "embargos de divergencia",
    "embargos infringentes",
    "embargos infringentes e de nulidade",
    "embargos infringentes na execucao fiscal",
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


def linhas_do_processo(
    consulta: dict[str, Any], vinculos: list[dict[str, Any]], *, sem_vinculo: bool,
    falha: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """As linhas de um processo numa fonte: uma por vínculo ou, sem nenhum, a que diz se a fonte o informa.

    Args:
        consulta: ``id_cnj``, ``tribunal`` e ``fonte`` da consulta.
        vinculos: As colunas do outro processo de cada vínculo, na ordem de preferência: o processo que a
            fonte cita de novo (o mesmo ``id_vinculado`` ou, sem ele em um dos dois, o mesmo número) fica com a
            primeira.
        sem_vinculo: A fonte declara que não há vínculo.
        falha: A :func:`linha_sem_informacao` do que não foi lido do processo: sai depois dos vínculos ou, sem
            nenhum, no lugar do ``sem_vinculo``.
    """
    falhas = [] if falha is None else [falha]
    if falhas and not vinculos:
        return falhas
    if not vinculos:
        return [{**consulta, "situacao": "sem_vinculo"} if sem_vinculo else linha_sem_informacao(consulta)]
    return [
        {**consulta, "situacao": "vinculado", "tipo": tipo_da_classe(vinculo.get("classe")), **vinculo}
        for vinculo in _sem_citacao_repetida(vinculos)
    ] + falhas


def linha_sem_informacao(consulta: dict[str, Any], motivo: str | None = None) -> dict[str, Any]:
    """A linha do processo de que não se sabe se há vínculo, com o ``motivo`` da falha, se houve."""
    return {**consulta, "situacao": "nao_informado", COLUNA_MOTIVO_FALHA: motivo}


def _sem_citacao_repetida(vinculos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os ``vinculos`` sem o processo já citado antes, que só recebe da nova citação o código e a classe que faltem."""
    unicos: list[dict[str, Any]] = []
    for vinculo in vinculos:
        anterior = next((unico for unico in unicos if _mesmo_processo(unico, vinculo)), None)
        if anterior is None:
            unicos.append(dict(vinculo))
            continue
        for coluna in ("id_vinculado", "classe"):
            anterior[coluna] = anterior.get(coluna) or vinculo.get(coluna)
    return unicos


def _mesmo_processo(um: dict[str, Any], outro: dict[str, Any]) -> bool:
    """O mesmo código ou, se um dos dois veio sem ele, o mesmo número."""
    if um.get("id_vinculado") and outro.get("id_vinculado"):
        return bool(um["id_vinculado"] == outro["id_vinculado"])
    numero = um.get("processo_vinculado")
    return numero is not None and numero == outro.get("processo_vinculado")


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
