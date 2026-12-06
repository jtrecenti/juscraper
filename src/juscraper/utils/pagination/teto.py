"""Portais que só entregam os primeiros resultados de uma busca.

Dois casos: o portal que informa o total inteiro e corta a entrega num teto
(TJBA, TJMT, TJPB, TJRO), e o que para a própria contagem no teto (ComunicaCNJ,
TJPA), em que o total real fica desconhecido. O Falcão junta os dois: entrega
os 200 primeiros e conta até 10000.
"""
from __future__ import annotations

import math
from typing import NamedTuple

from ...core.avisos import avisar
from .selecao import Paginas, maior_pagina


def recusar_alem_do_teto(paginas: Paginas | None, teto: int, *, tribunal: str) -> None:
    """Levanta se alguma página pedida passa de ``teto``, a última que o portal entrega.

    É o significado único de "página além do teto do portal" (TJBA, TJMT,
    TJPA, TJPB, TJRO e Falcão): erro antes de qualquer requisição, porque o portal
    responde com erro ou repete a última página. ``range`` crescente não é
    percorrido. Com ``paginas=None``, quem baixa avisa e para no teto (ver o
    ``teto`` de :func:`baixar_paginas_pedidas`).

    Raises:
        ValueError: Quando a maior página pedida passa de ``teto``.
    """
    if paginas is not None and (maior := maior_pagina(paginas)) > teto:
        raise ValueError(
            f"{tribunal}: o portal só entrega as {teto} primeiras páginas de uma busca, e foi pedida "
            f"a página {maior}. Restrinja a busca para alcançar os demais resultados."
        )


def limitar_ao_teto(paginas: Paginas | None, n_pags: int, teto: int, *, tribunal: str) -> int:
    """``n_pags`` limitado a ``teto``; com ``paginas=None`` e total acima do teto, ``UserWarning``.

    Avisos:
        ``UserWarning``: com ``paginas=None``, quando o total passa de
        ``teto``, porque o download para nele.
    """
    if n_pags <= teto:
        return n_pags
    if paginas is None:
        avisar(
            f"{tribunal}: a busca tem {n_pags} páginas, e o portal só entrega as {teto} primeiras; "
            "as demais não foram baixadas. Restrinja a busca para alcançá-las."
        )
    return teto


class ContagemComTeto(NamedTuple):
    """O portal que para a contagem num teto de resultados, para :func:`avisar_contagem_no_teto`.

    No ComunicaCNJ e no TJPA, a contagem para em 10000: no teto, ela não diz
    se a busca tem exatamente esse número ou mais, e o total de páginas lido
    nela fecha na última página do teto. É outro caso que o do ``teto`` de
    :func:`~juscraper.utils.pagination.baixar_paginas_pedidas` (TJBA, TJMT,
    TJPB e TJRO), em que a contagem traz o total inteiro e o aviso sai quando
    ele passa do teto.

    Attributes:
        tribunal: Sigla, que abre a mensagem.
        teto: Onde a contagem para, em resultados.
        rotulo: Prefixo do par de filtros de data que divide a busca
            (``"data_juntada"``: ``data_juntada_inicio``/``data_juntada_fim``).
    """

    tribunal: str
    teto: int
    rotulo: str

    def ultima_pagina(self, por_pagina: int) -> int:
        """A última página dentro do teto, com ``por_pagina`` resultados por página."""
        return math.ceil(self.teto / por_pagina)


def avisar_contagem_no_teto(
    contagem: ContagemComTeto, paginas: Paginas | None, n_resultados: int, n_pags: int
) -> None:
    """``UserWarning`` quando a contagem está no teto e a coleta pode parar antes do fim da busca.

    ``n_pags`` é a última página dentro do teto. O aviso sai com
    ``paginas=None`` e com a seleção cuja maior página passa de ``n_pags``: as
    duas pedem resultados que a contagem não alcança. A seleção dentro de
    ``n_pags`` não avisa, porque tudo o que ela pediu está ao alcance.

    Avisos:
        ``UserWarning``: com ``n_resultados`` no teto, nos casos acima.
    """
    if n_resultados < contagem.teto or (paginas is not None and maior_pagina(paginas) <= n_pags):
        return
    avisar(
        f"{contagem.tribunal}: a contagem parou no teto de {contagem.teto} resultados, e o portal não informa o "
        f"total real; a coleta para na página {n_pags}, e o resultado pode estar incompleto. Divida a busca em "
        f"janelas de {contagem.rotulo}_inicio/{contagem.rotulo}_fim."
    )
