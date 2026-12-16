"""Os avisos da busca do Falcao: a ordem instável da relevância e o alcance de 200 documentos.

Os limites do backend (o alcance e o teto da contagem) ficam em ``client.py``,
que os passa a cada chamada: os contratos os reduzem lá.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from ...core.avisos import avisar
from ...utils.busca_com_teto import descrever_contagem

if TYPE_CHECKING:
    from .schemas import InputListarDecisoesFalcao


class Limites(NamedTuple):
    """Os limites do backend ao usuário não autenticado: os documentos que ele entrega e onde a contagem para."""

    alcance: int
    teto_da_contagem: int


# A coleção sem data de juntada: não se divide por data, e nela também ``menos_recente`` variou entre
# chamadas (medido em 05/12/2026; ver docs/_dev/falcao.md > Divisão por data e retomada do Falcão).
SEM_DATA_DE_JUNTADA = "precedentes"


def avisar_ordem_instavel(inp: InputListarDecisoesFalcao) -> None:
    """Avisa, na ordem de relevância, que a coleta junta páginas de ordem instável (ver ``listar_decisoes``)."""
    if inp.ordenacao in (None, "mais_relevante"):
        avisar(
            "A ordem de relevância do Falcao (mais_relevante) varia entre chamadas da mesma busca: "
            "páginas requisitadas em momentos diferentes podem repetir ou omitir "
            "documentos. Para coleta de várias páginas, use ordenacao='menos_recente' com "
            "data_juntada_fim fechado no passado, ou confira duplicatas no resultado.",
            UserWarning,
        )


def avisar_alcance(
    inp: InputListarDecisoesFalcao, total: int, total_paginas: int, limites: Limites, *, pasta_antiga: bool = False
) -> None:
    """Com ``paginas=None``, avisa que a coleta sem divisão para no alcance e diz o que fazer.

    Chega aqui ``precedentes``, ``auto_chunk=False`` e a pasta antiga de
    ``retomada`` sem divisão (``pasta_antiga``), que segue sem dividir.
    """
    alcance = limites.alcance
    if inp.paginas_normalizadas is not None or total <= alcance:
        return
    if inp.colecao == SEM_DATA_DE_JUNTADA:
        saida = "A coleção precedentes não tem data de juntada: restrinja a busca por outro filtro para alcançá-los."
    elif pasta_antiga:
        saida = (
            "A pasta de retomada tem páginas de uma coleta sem divisão por data, que segue sem dividir; "
            "para baixar a busca inteira, dividida por data de juntada (auto_chunk=True), use outra pasta."
        )
    else:
        # ``auto_chunk`` faz parte da busca da pasta: a mesma pasta recusaria a divisão.
        pasta_nova = "numa pasta de retomada nova, " if inp.retomada is not None else ""
        saida = (
            f"Com auto_chunk=True (o default), {pasta_nova}a busca é dividida por data de juntada e baixada inteira."
        )
    quantos = descrever_contagem(total, limites.teto_da_contagem)  # o de BuscaComTeto.descrever
    avisar(
        f"Falcao: a busca tem {quantos} resultados, e o backend só entrega os {alcance} primeiros ao usuário "
        f"não autenticado; a coleta para na página {total_paginas}, e os demais não foram baixados. {saida}"
    )
