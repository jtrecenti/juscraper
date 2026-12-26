"""O ``cpopg`` do eSAJ no formato comum de ``jus.cpopg`` (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

from collections.abc import Hashable
from pathlib import Path
from typing import Any

from juscraper.common.sob_demanda import pd

from ...utils.consulta_padrao import CHAVE, Tabelas, advogado, advogados_da_coluna, com_chave, padronizada
from .falhas_processo import cnj_da_pasta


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
        pedidos = pd.Series([_cnj_do_arquivo(arquivo) for arquivo in basicos["file_path"]], index=basicos.index)
        basicos = basicos.assign(id_cnj=pedidos)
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


def _cnj_do_arquivo(arquivo: object) -> str | None:
    """O CNJ da pasta do arquivo baixado; ``None`` na linha sem arquivo (a falha, com o CNJ em ``processo``)."""
    return cnj_da_pasta(Path(arquivo)) if isinstance(arquivo, str) else None


def _ligada(tabela: pd.DataFrame, chave_do_arquivo: dict[object, dict[Hashable, Any]], nome: str) -> pd.DataFrame:
    """A tabela ligada a ``basicos`` pela chave comum em vez de ``file_path``."""
    sem_chave = dict.fromkeys(CHAVE)
    chaves = pd.DataFrame(
        [chave_do_arquivo.get(arquivo, sem_chave) for arquivo in tabela.get("file_path", [])],
        columns=list(CHAVE),
        index=tabela.index,
    )
    ligada = com_chave(pd.concat([chaves, tabela.drop(columns=["file_path", *CHAVE], errors="ignore")], axis=1))
    if nome == "partes" and "advogados" in ligada:
        ligada.insert(len(CHAVE), "polo", None)
        ligada["advogados"] = advogados_da_coluna(ligada, advogado)
    return ligada
