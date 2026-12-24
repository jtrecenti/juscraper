"""O ``cpopg`` do eSAJ no formato comum de ``jus.cpopg`` (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

import pandas as pd

from ...utils.consulta_padrao import Tabelas, advogado, advogados_da_coluna, com_chave, padronizada


def padronizar_cpopg(saida: dict[str, pd.DataFrame] | pd.DataFrame) -> Tabelas:
    """As tabelas do :meth:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper.cpopg` ligadas por ``id_cnj``.

    ``basicos`` vira ``processos``; as demais tabelas, ligadas a ``basicos`` por ``file_path`` (o
    arquivo baixado, que some ao fim da chamada), passam a ter ``id_cnj`` e ``processo``. Os
    ``advogados`` de cada parte, nomes, viram ``{"nome", "oab"}``, sem a OAB, que a página não traz.
    O parcial da coleta com ``retomada`` que parou no meio é só ``basicos``.
    """
    tabelas = {"basicos": saida} if isinstance(saida, pd.DataFrame) else saida
    basicos = tabelas["basicos"]
    numero_do_arquivo = (
        dict(zip(basicos["file_path"], basicos["processo"], strict=True)) if "file_path" in basicos else {}
    )
    processos = com_chave(basicos.drop(columns="file_path", errors="ignore"))
    outras = {
        nome: _ligada(tabela, numero_do_arquivo, nome) for nome, tabela in tabelas.items() if nome != "basicos"
    }
    return padronizada(processos, **outras)


def _ligada(tabela: pd.DataFrame, numero_do_arquivo: dict[object, object], nome: str) -> pd.DataFrame:
    """A tabela ligada a ``basicos`` por ``id_cnj`` e ``processo`` em vez de ``file_path``."""
    ligada = tabela.drop(columns="file_path", errors="ignore")
    ligada.insert(0, "processo", [numero_do_arquivo.get(arquivo) for arquivo in tabela.get("file_path", [])])
    ligada = com_chave(ligada)
    if nome == "partes" and "advogados" in ligada:
        ligada.insert(2, "polo", None)
        ligada["advogados"] = advogados_da_coluna(ligada, advogado)
    return ligada
