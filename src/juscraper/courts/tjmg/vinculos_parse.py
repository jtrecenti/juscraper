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

from juscraper.common.sob_demanda import pd

from ...common.cnj import clean_cnj, cnj_formatado, format_cnj, split_cnj
from ...utils.vinculos import linha_sem_informacao, linhas_do_processo, tabela_de_vinculos, tipo_da_classe
from .cposg_parse import format_numero_tjmg, parse_resultado

_Origens = list[tuple[dict[str, Any], str | None]]

_DIGITOS_DO_CNJ, _DIGITOS_DO_NUMERO_TJMG, _DIGITOS_DO_NUMERO_ANTIGO = 20, 17, 13
_DA_BUSCA = "Resultado da busca pelo número"
_SUFIXO_DA_CLASSE = re.compile(r"\s*-?\s*\bC[rv]$")
_CLASSES_ABREVIADAS = {
    "Ap Cível/Rem Necessária": "Apelação / Remessa Necessária",
    "Agravo em Resp": "Agravo em Recurso Especial",
    "Cumprimento Prov.Sentença": "Cumprimento Provisório de Sentença",
    "Emb Infring e de Nulidade": "Embargos Infringentes e de Nulidade",
    "Rec em Sentido Estrito": "Recurso em Sentido Estrito",
    "RExt com Agravo": "Agravo em Recurso Extraordinário",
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
    """O processo de que o número pedido veio, se ele nasceu no 2º grau, e os recursos que vieram dele, num nível só.

    O número de 1º grau é do processo, e todo recurso com ele é um derivado. O que nasceu no tribunal é do próprio
    recurso (o agravo de instrumento): só é derivado o que vem dele (os embargos do agravo).
    """
    origens = _origens(recursos, id_cnj)
    proprios = [(recurso, origem) for recurso, origem in origens if recurso["processo"] == id_cnj]
    no_segundo_grau = _nasceu_no_segundo_grau(id_cnj)
    principais = {origem: recurso for recurso, origem in proprios if no_segundo_grau and origem and origem != id_cnj}
    return [
        *(_principal(recurso, origem) for origem, recurso in principais.items()),
        *(_recurso(recurso, "derivado") for recurso, origem in proprios if not no_segundo_grau or origem == id_cnj),
        *_de_outros_numeros(origens, id_cnj, set(principais)),
    ]


def _de_outros_numeros(origens: _Origens, id_cnj: str, principais: set[str]) -> list[dict[str, Any]]:
    """Os vínculos com os recursos de outro CNJ que a busca listou.

    Ficam de fora os recursos do principal (inclusive o outro agravo contra o mesmo processo) e o que vem de outro
    recurso listado (os embargos do agravo): saem na consulta do número de que vêm.
    """
    da_pagina = {recurso["processo"] for recurso, _ in origens}
    vinculos = []
    for recurso, origem in origens:
        numero = recurso["processo"]
        if numero == id_cnj or numero in principais or origem in principais:
            continue
        if origem == id_cnj:
            vinculos.append(_recurso(recurso, "derivado"))
        # A apelação também tem o próprio número na origem, o do processo; os embargos, o do recurso embargado.
        elif origem not in da_pagina or (origem == numero and _recurso_de_origem(recurso) is None):
            vinculos.append(_recurso(recurso, "relacionado"))
    return vinculos


def _origens(recursos: list[dict[str, Any]], id_cnj: str) -> _Origens:
    """Cada recurso com o número do processo de que veio, lido de "Documento Origem".

    É o CNJ, também quando a página traz o número TJMG de um recurso listado ou o número antigo do pedido ou de um
    processo listado. Sem o CNJ na página, é o número como ela o traz. ``None`` sem número de processo no campo.
    """
    por_interno: dict[str | None, str] = {recurso["processo_interno"]: recurso["processo"] for recurso in recursos}
    por_antigo = {_numero_antigo(cnj): cnj for cnj in [*(recurso["processo"] for recurso in recursos), id_cnj]}

    def origem(recurso: dict[str, Any]) -> str | None:
        escrito = recurso["documento_origem"] or ""
        digitos = clean_cnj(escrito)
        if len(digitos) == _DIGITOS_DO_CNJ:
            return format_cnj(digitos)
        if (interno := _recurso_de_origem(recurso)) is not None:
            return por_interno.get(interno, interno)
        return por_antigo.get(digitos, escrito) if len(digitos) == _DIGITOS_DO_NUMERO_ANTIGO else None

    return [(recurso, origem(recurso)) for recurso in recursos]


def _principal(recurso: dict[str, Any], origem: str) -> dict[str, Any]:
    # O recurso que a página cita sem listar: só se sabe o número TJMG dele.
    so_o_interno = origem == _recurso_de_origem(recurso)
    return {
        "sentido": "principal",
        "processo_vinculado": None if so_o_interno else origem,
        "id_vinculado": origem if so_o_interno else None,
        "relacao": _relacao(recurso),
    }


def _recurso(recurso: dict[str, Any], sentido: str) -> dict[str, Any]:
    classe = _SUFIXO_DA_CLASSE.sub("", recurso["classe"] or "")
    return {
        "sentido": sentido,
        "tipo": tipo_da_classe(_CLASSES_ABREVIADAS.get(classe, classe)),
        "processo_vinculado": recurso["processo"],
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
    return bool(split_cnj(id_cnj)["orgao"] == "0000")


def _recurso_de_origem(recurso: dict[str, Any]) -> str | None:
    """O número TJMG (``1.0000.26.149284-7/001``) do recurso de que este vem; ``None`` quando a origem é outra."""
    digitos = clean_cnj(recurso["documento_origem"] or "")
    return format_numero_tjmg(digitos) if len(digitos) == _DIGITOS_DO_NUMERO_TJMG else None


def _numero_antigo(cnj: str) -> str:
    """O número do Siscom de um CNJ do 1º grau: 0037050-21.2010.8.13.0439 é o 0439 10 003705-0."""
    partes = split_cnj(cnj)
    return f"{partes['orgao']}{partes['ano'][2:]}{partes['num']}"
