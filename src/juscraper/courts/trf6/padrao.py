"""O ``cpopg`` do eproc do TRF6 no formato comum de ``jus.cpopg`` (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

import re
from typing import Any

from juscraper.common.sob_demanda import pd

from ...core.tabelas import tabela
from ...utils.consulta_padrao import (
    CHAVE,
    COLUNAS_PARTES,
    Tabelas,
    advogado,
    com_chave,
    linhas_da_lista,
    listas_com_chave,
    nao_encontrado_na_linha_so_com_numero,
    padronizada,
)

_POLOS = {"polo_ativo": "ativo", "polo_passivo": "passivo", "mpf": "mpf", "perito": "perito"}

# "Nome (000.**********)": o documento mascarado no fim da parte.
_DOCUMENTO = re.compile(r"^(?P<nome>.+?)\s*\((?P<documento>[\dX*./-]+)\)$")
# "Advogado Ficticio 1 MG000000": a OAB no fim do representante.
_OAB = re.compile(r"^(?P<nome>.+?)\s+(?P<oab>[A-Z]{2}\d{3,}[A-Z]?)$")
_SEM_DOCUMENTO = "Evento não gerou documento(s)"


def _parte(descricao: str) -> dict[str, Any]:
    """``"- Nome (doc) | Advogado MG000000 | Procuradoria"`` em ``nome``, ``documento`` e ``advogados``."""
    parte, *representantes = (trecho.strip() for trecho in descricao.split(" | "))
    parte = parte.removeprefix("-").strip()
    achado = _DOCUMENTO.match(parte)
    advogados = []
    for representante in representantes:
        oab = _OAB.match(representante)
        advogados.append(advogado(oab["nome"], oab["oab"]) if oab else advogado(representante))
    return {
        "nome": achado["nome"] if achado else parte,
        "documento": achado["documento"] if achado else None,
        "advogados": advogados,
    }


def _partes(processos: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por parte dos polos, do MPF e do perito; o eproc não diz o tipo da parte no polo."""
    linhas = [
        {**chave, "polo": polo, "tipo": None, **_parte(str(item.get("descricao") or ""))}
        for coluna, polo in _POLOS.items()
        for chave, itens in listas_com_chave(processos, coluna)
        for item in itens
    ]
    return tabela(linhas, COLUNAS_PARTES)


def padronizar_cpopg(saida: pd.DataFrame) -> Tabelas:
    """O :meth:`~juscraper.courts.trf6.client.TRF6Scraper.cpopg` em tabelas ligadas por ``id_cnj``.

    ``assunto`` é o assunto principal da lista ``assuntos``, que vira a tabela ``assuntos``. Nas
    ``movimentacoes``, ``descricao`` é o ``movimento``, e ``documentos`` vira ``documento`` (``None`` no
    evento sem documento). A linha só com o número sai ``nao_encontrado``. ``data_autuacao`` fica
    com o nome: a autuação do eproc não é a distribuição.
    """
    processos = nao_encontrado_na_linha_so_com_numero(com_chave(saida))
    assuntos = linhas_da_lista(processos, "assuntos")
    principal: dict[tuple[object, object], object] = {}
    if "principal" in assuntos:
        for id_cnj, pagina, descricao, e_principal in zip(
            assuntos["id_cnj"], assuntos["pagina"], assuntos["descricao"], assuntos["principal"], strict=True
        ):
            if e_principal == "Sim":
                principal.setdefault((id_cnj, pagina), descricao)
    movimentacoes = linhas_da_lista(processos, "movimentacoes", {"descricao": "movimento", "documentos": "documento"})
    if "documento" in movimentacoes:
        movimentacoes["documento"] = movimentacoes["documento"].where(movimentacoes["documento"] != _SEM_DOCUMENTO)
    resumo = processos.drop(columns=[*_POLOS, "assuntos", "movimentacoes"], errors="ignore")
    resumo.insert(
        len(CHAVE),
        "assunto",
        [principal.get(chave) for chave in zip(resumo["id_cnj"], resumo["pagina"], strict=True)],
    )
    return padronizada(resumo, partes=_partes(processos), movimentacoes=movimentacoes, assuntos=assuntos)
