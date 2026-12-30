"""Os avisos da busca do Falcao: a ordem instável, o alcance de 200 documentos e os tribunais que pararam."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import TYPE_CHECKING, NamedTuple

from ...common.avisos import avisar
from ...common.lacunas import LacunaDaBusca, avisar_lacunas
from ...utils.divisao import descrever_contagem
from .schemas import valores_do_filtro

if TYPE_CHECKING:
    from .schemas import InputListarDecisoesFalcao


class Limites(NamedTuple):
    """Os limites do backend ao usuário não autenticado: os documentos que ele entrega e onde a contagem para."""

    alcance: int
    teto_da_contagem: int


# A coleção sem data de juntada: não se divide por data, e nela também ``menos_recente`` variou entre
# chamadas (medido em 05/12/2026: com 5 por página, a página 2 veio em duas versões em três pedidos seguidos).
SEM_DATA_DE_JUNTADA = "precedentes"


_MEDIDA_EM = date(2026, 12, 30)
_DECISOES = ("acordaos", "sentencas", "decisoesmonocraticas")

# O tribunal, as coleções medidas e o período em que ele quase não tem documentos. A data é a da juntada, que faz aqui
# o papel da de publicação.
LACUNAS: tuple[tuple[str, tuple[str, ...], LacunaDaBusca], ...] = (
    ("TRT10", _DECISOES, LacunaDaBusca(
        date(2026, 11, 17), None, _MEDIDA_EM,
        "os últimos documentos do TRT10 eram de 22/11/2026 (acórdãos), 16/11/2026 (sentenças) e 23/11/2026 "
        "(monocráticas)",
        data="publicacao",
    )),
    ("TRT14", _DECISOES, LacunaDaBusca(
        date(2026, 10, 24), None, _MEDIDA_EM,
        "os últimos documentos do TRT14 eram de 23/10/2026 (acórdãos) e 28/10/2026 (sentenças e monocráticas)",
        data="publicacao",
    )),
    ("TRT16", ("acordaos",), LacunaDaBusca(
        date(2026, 4, 1), None, _MEDIDA_EM,
        "o TRT16 tinha 176 acórdãos de abril de 2026, 9 de maio a agosto e nenhum de setembro em diante, contra 612 "
        "em fevereiro",
        data="publicacao",
    )),
)


def avisar_tribunais_parados(inp: InputListarDecisoesFalcao) -> None:
    """Avisa dos tribunais de :data:`LACUNAS` que a busca alcança, pela coleção, por ``tribunais`` e pela juntada."""
    tribunais = valores_do_filtro(inp.tribunais)
    lacunas = [
        lacuna for tribunal, colecoes, lacuna in LACUNAS
        if inp.colecao in colecoes and (not tribunais or tribunal in tribunais)
    ]
    juntada = SimpleNamespace(data_publicacao_inicio=inp.data_juntada_inicio, data_publicacao_fim=inp.data_juntada_fim)
    avisar_lacunas("Falcao", lacunas, juntada)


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


def avisar_alcance(inp: InputListarDecisoesFalcao, total: int, total_paginas: int, limites: Limites) -> None:
    """Com ``paginas=None``, avisa que a coleta sem divisão (``precedentes``, ``auto_chunk=False``) parou no alcance."""
    alcance = limites.alcance
    if inp.paginas_normalizadas is not None or total <= alcance:
        return
    if inp.colecao == SEM_DATA_DE_JUNTADA:
        saida = "A coleção precedentes não tem data de juntada: restrinja a busca por outro filtro para alcançá-los."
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
