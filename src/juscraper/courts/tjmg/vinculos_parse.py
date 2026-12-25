"""Leitura dos vínculos de um processo na página de resultado do ``cposg`` do TJMG, para o ``vinculos``.

A busca por um CNJ lista os recursos com esse número e outros do mesmo processo, como o agravo de instrumento, que
tem CNJ próprio. Em cada um, "Documento Origem" diz de onde ele veio: o CNJ do processo, o número antigo dele (o do
Siscom, de 13 dígitos) ou o número TJMG de outro recurso. O recurso em segredo de justiça vem só com os números.

A marca "Principal" não entra na conta: ela sai em todo recurso de que outro dependa (a apelação e os embargos dela,
quando há recurso especial contra os embargos), e não no processo principal (medido em 25/12/2026, #1408).
"""
from __future__ import annotations

import re
from typing import Any

import pandas as pd

from ...common.cnj import clean_cnj, cnj_formatado, format_cnj
from ...common.texto import chave_de_comparacao
from ...utils.vinculos import linha_sem_informacao, linhas_do_processo, tabela_de_vinculos, tipo_da_classe
from .cposg_parse import format_numero_tjmg, parse_resultado

_DA_BUSCA = "Resultado da busca pelo número"
_SUFIXO_DA_CLASSE = re.compile(r"\s*-?\s*\bC[rv]$")
_CLASSES_ABREVIADAS = {
    "agravo em resp": "Agravo em Recurso Especial",
    "cumprimento prov.sentenca": "Cumprimento Provisório de Sentença",
    "emb infring e de nulidade": "Embargos Infringentes e de Nulidade",
    "rec em sentido estrito": "Recurso em Sentido Estrito",
    "rext com agravo": "Agravo em Recurso Extraordinário",
}
"""As classes que o TJMG abrevia, da lista do formulário do ``cjsg``, no nome que ``tipo_da_classe`` conhece."""


def vinculos_do_item(item: dict[str, Any]) -> pd.DataFrame:
    """A tabela de vínculos de um item de :func:`~.cposg_download.baixar_numeros`, sem as páginas de partes."""
    consulta = {"id_cnj": cnj_formatado(item["id_cnj"]), "tribunal": "TJMG", "fonte": "cposg"}
    if item["motivo_falha"] is not None:
        return tabela_de_vinculos([linha_sem_informacao(consulta, item["motivo_falha"])])
    vinculos = _vinculos_da_pagina(parse_resultado(item["resultado"]), consulta["id_cnj"])
    # A página nunca declara que não há vínculo: o número que o portal não tem é "nao_encontrado".
    return tabela_de_vinculos(linhas_do_processo(consulta, vinculos, sem_vinculo=False))


def _vinculos_da_pagina(recursos: list[dict[str, Any]], id_cnj: str) -> list[dict[str, Any]]:
    """O principal do número pedido, se ele nasceu no 2º grau, e os recursos que a busca lista."""
    cnjs = {recurso["processo"] for recurso in recursos} | {id_cnj}
    proprios = [recurso for recurso in recursos if recurso["processo"] == id_cnj]
    principais = [
        {
            "sentido": "principal",
            "tipo": "outro",
            "processo_vinculado": numero,
            "id_vinculado": None if numero else recurso["documento_origem"],
            "relacao": _relacao(recurso),
        }
        for recurso in proprios
        if _nasceu_no_segundo_grau(id_cnj) and _origem_fora_do_tribunal(recurso)
        and (numero := _cnj_da_origem(recurso, cnjs)) != id_cnj
    ]
    numeros_dos_principais: set[str] = {numero for p in principais if (numero := p["processo_vinculado"])}
    return [
        *principais,
        *(_recurso(recurso, "derivado", None) for recurso in proprios if _e_recurso_do_numero(recurso, id_cnj)),
        *_de_outros_numeros(recursos, id_cnj, cnjs | numeros_dos_principais, numeros_dos_principais),
    ]


def _e_recurso_do_numero(recurso: dict[str, Any], id_cnj: str) -> bool:
    """Se o recurso de mesmo CNJ é outro processo, e não o próprio pedido.

    O número de 1º grau é do processo, e todo recurso com ele é um derivado. O que nasceu no tribunal é do próprio
    recurso (o agravo de instrumento): só é derivado o que vem de outro recurso (os embargos do agravo).
    """
    return not _nasceu_no_segundo_grau(id_cnj) or _recurso_de_origem(recurso) is not None


def _de_outros_numeros(
    recursos: list[dict[str, Any]], id_cnj: str, cnjs: set[str], principais: set[str]
) -> list[dict[str, Any]]:
    """Os vínculos com os recursos de outro CNJ que a busca listou, num nível só.

    Ficam de fora os recursos do principal (inclusive o outro agravo contra o mesmo processo) e o que vem de outro
    recurso listado (os embargos do agravo): saem na consulta do número de que vêm.
    """
    por_interno = {recurso["processo_interno"]: recurso["processo"] for recurso in recursos}
    vinculos = []
    for recurso in recursos:
        numero = recurso["processo"]
        origem = por_interno.get(_recurso_de_origem(recurso)) or _cnj_da_origem(recurso, cnjs)
        de_outro_da_pagina = origem in cnjs - {id_cnj} and (origem != numero or _recurso_de_origem(recurso) is not None)
        if numero == id_cnj or numero in principais or de_outro_da_pagina:
            continue
        vinculos.append(_recurso(recurso, "derivado" if origem == id_cnj else "relacionado", numero))
    return vinculos


def _recurso(recurso: dict[str, Any], sentido: str, numero: str | None) -> dict[str, Any]:
    classe = _SUFIXO_DA_CLASSE.sub("", recurso["classe"] or "")
    return {
        "sentido": sentido,
        "tipo": tipo_da_classe(_CLASSES_ABREVIADAS.get(chave_de_comparacao(classe), classe)),
        "processo_vinculado": numero,
        "id_vinculado": recurso["processo_interno"],
        "classe": recurso["classe"] or None,
        "relacao": _relacao(recurso),
        "data": recurso["data_cadastramento"],
    }


def _relacao(recurso: dict[str, Any]) -> str:
    """O campo que liga os dois, com o tipo que a página dá ("Documento Origem (Petição inicial)"), ou a busca."""
    if not recurso["documento_origem"]:
        return _DA_BUSCA
    tipo = recurso["tipo_documento_origem"]
    return f"Documento Origem ({tipo})" if tipo else "Documento Origem"


def _nasceu_no_segundo_grau(id_cnj: str) -> bool:
    """Se o número é de processo originário do tribunal: a unidade de origem é ``0000`` (Resolução CNJ 65/2008)."""
    return id_cnj.endswith(".0000")


def _digitos_da_origem(recurso: dict[str, Any]) -> str:
    return clean_cnj(recurso["documento_origem"] or "")


def _recurso_de_origem(recurso: dict[str, Any]) -> str | None:
    """O número TJMG (``1.0000.26.149284-7/001``) do recurso de que este vem; ``None`` quando a origem é outra."""
    digitos = _digitos_da_origem(recurso)
    return format_numero_tjmg(digitos) if len(digitos) == 17 else None


def _origem_fora_do_tribunal(recurso: dict[str, Any]) -> bool:
    return bool(_digitos_da_origem(recurso)) and _recurso_de_origem(recurso) is None


def _cnj_da_origem(recurso: dict[str, Any], cnjs: set[str]) -> str | None:
    """O CNJ do documento de origem: o que a página traz ou, no número antigo, o dos ``cnjs`` que corresponde a ele."""
    digitos = _digitos_da_origem(recurso)
    if len(digitos) == 20:
        return format_cnj(digitos)
    return next((cnj for cnj in sorted(cnjs) if digitos and digitos == _numero_antigo(cnj)), None)


def _numero_antigo(cnj: str) -> str:
    """O número do Siscom de um CNJ do 1º grau: 0037050-21.2010.8.13.0439 é o 0439 10 003705-0."""
    digitos = clean_cnj(cnj)
    return digitos[16:] + digitos[11:13] + digitos[:7]
