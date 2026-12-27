"""O ``cpopg`` e o ``cposg`` do eSAJ no formato comum das consultas (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from juscraper.common.sob_demanda import pd

from ...core.tabelas import tabela as montar_tabela
from ...utils.consulta_padrao import (
    CHAVE,
    COLUNAS_PARTES,
    Tabelas,
    advogado,
    advogados_da_coluna,
    com_chave,
    linhas_da_lista,
    listas_com_chave,
    padronizada,
)
from .cpopg_parse import com_identidade

_OUTRAS_LISTAS = ("historico", "decisoes", "composicao", "primeira_inst")
"""As listas do ``cposg`` que viram tabela como vêm, além de ``partes`` e ``movimentacoes``."""


def padronizar_cpopg(saida: dict[str, pd.DataFrame] | pd.DataFrame) -> Tabelas:
    """As tabelas do :meth:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper.cpopg` ligadas pela chave comum.

    ``basicos`` vira ``processos``, com uma ``pagina`` por arquivo do número pedido, e ``id_cnj`` é o
    número da pasta do arquivo (``<download>/<cnj>/<arquivo>.html``), o pedido. As demais tabelas,
    ligadas a ``basicos`` por ``file_path`` (o arquivo baixado, que some ao fim da chamada), passam a ter
    a chave dele. Os ``advogados`` de cada parte, nomes, viram ``{"nome", "oab"}``, sem a OAB, que a
    página não traz. O parcial da coleta com ``retomada`` que parou no meio é só ``basicos``.
    """
    tabelas = {"basicos": saida} if isinstance(saida, pd.DataFrame) else saida
    basicos = tabelas["basicos"]
    if "file_path" in basicos:
        basicos = com_identidade(basicos)
    processos = com_chave(basicos)
    chave_do_arquivo: dict[object, dict[Hashable, Any]] = (
        dict(zip(processos["file_path"], processos[list(CHAVE)].to_dict("records"), strict=True))
        if "file_path" in processos
        else {}
    )
    outras = {
        nome: _ligada(tabela, chave_do_arquivo, nome) for nome, tabela in tabelas.items() if nome != "basicos"
    }
    return padronizada(processos.drop(columns="file_path", errors="ignore"), **outras)


def _ligada(tabela: pd.DataFrame, chave_do_arquivo: dict[object, dict[Hashable, Any]], nome: str) -> pd.DataFrame:
    """A tabela ligada a ``basicos`` pela chave comum em vez de ``file_path``."""
    sem_chave = dict.fromkeys(CHAVE)
    chaves = pd.DataFrame(
        [chave_do_arquivo.get(arquivo, sem_chave) for arquivo in tabela.get("file_path", [])],
        columns=list(CHAVE),
        index=tabela.index,
    )
    # ``cd_processo`` fica só em ``processos``, como no ``cposg``: aqui, quem distingue a página é a chave.
    resto = tabela.drop(columns=["file_path", "cd_processo", *CHAVE], errors="ignore")
    ligada = com_chave(pd.concat([chaves, resto], axis=1))
    if nome == "partes" and "advogados" in ligada:
        ligada.insert(len(CHAVE), "polo", None)
        ligada["advogados"] = advogados_da_coluna(ligada, advogado)
    return ligada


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
    return montar_tabela(linhas, COLUNAS_PARTES)


def padronizar_cposg(saida: pd.DataFrame) -> Tabelas:
    """O :meth:`~juscraper.courts._esaj.cposg.EsajCposgScraper.cposg` em tabelas ligadas por ``id_cnj``.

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
