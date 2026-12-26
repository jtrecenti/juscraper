"""O ``cposg`` do TJMG no formato comum de ``jus.cposg`` (:mod:`juscraper.utils.consulta_padrao`)."""
from __future__ import annotations

from juscraper.common.sob_demanda import pd

from ...utils.consulta_padrao import (
    CHAVE,
    Tabelas,
    advogado,
    advogados_da_coluna,
    com_chave,
    linhas_da_lista,
    padronizada,
)


def padronizar_cposg(saida: pd.DataFrame) -> Tabelas:
    """O :meth:`~juscraper.courts.tjmg.client.TJMGScraper.cposg` em tabelas ligadas por ``id_cnj``.

    Uma linha de ``processos`` por recurso: ``id_cnj`` é o número pedido, e ``processo``, o do
    recurso. ``partes`` vira tabela, com os advogados em ``{"nome", "oab"}``.
    """
    processos = com_chave(saida)
    partes = linhas_da_lista(processos, "partes")
    if "advogados" in partes:
        partes.insert(len(CHAVE), "polo", None)
        partes["advogados"] = advogados_da_coluna(partes, lambda item: advogado(item.get("nome"), item.get("oab")))
    return padronizada(processos.drop(columns="partes", errors="ignore"), partes=partes)
