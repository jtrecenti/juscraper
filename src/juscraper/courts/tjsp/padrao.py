"""O ``cposg`` do TJSP no formato comum de ``jus.cposg`` (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

from typing import Any

import pandas as pd

from ...utils.consulta_padrao import (
    CHAVE,
    COLUNAS_PARTES,
    Tabelas,
    advogado,
    com_chave,
    linhas_da_lista,
    padronizada,
    sem_colunas,
)

_LISTAS = ("movimentacoes", "partes", "historico", "decisoes", "composicao", "primeira_inst")


def _partes(processos: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por parte; quem a página lista sob ela com outro papel (o advogado) entra nos ``advogados``.

    Cada pessoa vem com o ``id_parte`` da parte na página, o ``parte`` (o tipo dela, "Apelante") e o
    ``papel`` (o próprio tipo, na parte; "Advogado", no advogado).
    """
    linhas: list[dict[str, Any]] = []
    da_parte: dict[tuple[object, ...], dict[str, Any]] = {}
    for item in linhas_da_lista(processos, "partes").to_dict("records"):
        da_pagina = {coluna: item[coluna] for coluna in CHAVE}
        chave = (*da_pagina.values(), item.get("id_parte"))
        if chave in da_parte and item.get("papel") != item.get("parte"):
            da_parte[chave]["advogados"].append(advogado(item.get("nome")))
            continue
        linha = {
            **da_pagina, "polo": None, "tipo": item.get("parte"),
            "nome": item.get("nome"), "documento": None, "advogados": [],
        }
        da_parte.setdefault(chave, linha)
        linhas.append(linha)
    return pd.DataFrame(linhas, columns=None if linhas else list(COLUNAS_PARTES))


def padronizar_cposg(saida: pd.DataFrame) -> Tabelas:
    """O :meth:`~juscraper.courts.tjsp.client.TJSPScraper.cposg` em tabelas ligadas por ``id_cnj``.

    Os nomes seguem o ``cpopg`` do eSAJ: ``status`` é ``situacao``, ``valor_da_acao`` é ``valor_acao``
    e, nas movimentações, ``descricao`` (o complemento) é ``observacao``. As listas viram tabelas
    com o nome delas.
    """
    processos = com_chave(saida.drop(columns="id_original", errors="ignore")).rename(
        columns={"status": "situacao", "valor_da_acao": "valor_acao"}
    )
    outras = {
        lista: linhas_da_lista(processos, lista) for lista in _LISTAS if lista not in {"movimentacoes", "partes"}
    }
    return padronizada(
        sem_colunas(processos, _LISTAS),
        partes=_partes(processos),
        movimentacoes=linhas_da_lista(processos, "movimentacoes", {"descricao": "observacao"}),
        **outras,
    )
