"""O ``cposg`` do TJSP no formato comum de ``jus.cposg`` (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

from typing import Any

from juscraper.common.sob_demanda import pd

from ...core.tabelas import tabela
from ...utils.consulta_padrao import (
    COLUNAS_PARTES,
    Tabelas,
    advogado,
    com_chave,
    linhas_da_lista,
    listas_com_chave,
    padronizada,
)

_OUTRAS_LISTAS = ("historico", "decisoes", "composicao", "primeira_inst")
"""As listas do ``cposg`` que viram tabela como vêm, além de ``partes`` e ``movimentacoes``."""


def _partes(processos: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por parte; quem a página lista sob ela com outro papel (o advogado) entra nos ``advogados``.

    Cada pessoa vem com o ``id_parte`` da parte na página, o ``parte`` (o tipo dela, "Apelante") e o
    ``papel`` (o próprio tipo, na parte; "Advogado", no advogado).
    """
    linhas: list[dict[str, Any]] = []
    for da_pagina, itens in listas_com_chave(processos, "partes"):
        da_parte: dict[object, dict[str, Any]] = {}
        for item in itens:
            id_parte = item.get("id_parte")
            if id_parte in da_parte and item.get("papel") != item.get("parte"):
                da_parte[id_parte]["advogados"].append(advogado(item.get("nome")))
                continue
            linha = {
                **da_pagina, "polo": None, "tipo": item.get("parte"),
                "nome": item.get("nome"), "documento": None, "advogados": [],
            }
            da_parte.setdefault(id_parte, linha)
            linhas.append(linha)
    return tabela(linhas, COLUNAS_PARTES)


def padronizar_cposg(saida: pd.DataFrame) -> Tabelas:
    """O :meth:`~juscraper.courts.tjsp.client.TJSPScraper.cposg` em tabelas ligadas por ``id_cnj``.

    Os nomes seguem o ``cpopg`` do eSAJ: ``status`` é ``situacao``, ``valor_da_acao`` é ``valor_acao``
    e, nas movimentações, ``descricao`` (o complemento) é ``observacao``. As listas viram tabelas
    com o nome delas.
    """
    processos = com_chave(saida.drop(columns="id_original", errors="ignore")).rename(
        columns={"status": "situacao", "valor_da_acao": "valor_acao"}
    )
    outras = {lista: linhas_da_lista(processos, lista) for lista in _OUTRAS_LISTAS}
    return padronizada(
        processos.drop(columns=[*_OUTRAS_LISTAS, "partes", "movimentacoes"], errors="ignore"),
        partes=_partes(processos),
        movimentacoes=linhas_da_lista(processos, "movimentacoes", {"descricao": "observacao"}),
        **outras,
    )
