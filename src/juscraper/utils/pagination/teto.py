"""Portais que só entregam os primeiros resultados de uma busca.

Aqui ficam o teto de páginas, comum a todo portal com teto: a recusa da
página além dele e o corte do total que passa dele (TJBA, TJMT, TJPB, TJRO).
O portal cuja contagem para num teto, em que o total real fica desconhecido
(ComunicaCNJ, TJPA, TJPE, e o Falcão, que entrega 200 e conta até 10000), se
declara pela ``BuscaComTeto`` (``teto_da_contagem``), de que saem os avisos
desse caso (:meth:`~juscraper.utils.busca_com_teto.BuscaComTeto.avisar_contagem_no_teto`).
"""
from __future__ import annotations

from ...common.avisos import avisar
from ...common.selecao import Paginas, maior_pagina


def _as_primeiras_paginas(teto: int) -> str:
    """As páginas que o portal entrega, no singular com ``teto`` 1 (o eproc do TJSP)."""
    return "a primeira página" if teto == 1 else f"as {teto} primeiras páginas"


def recusar_alem_do_teto(paginas: Paginas | None, teto: int, *, tribunal: str) -> None:
    """Levanta se alguma página pedida passa de ``teto``, a última que o portal entrega.

    É o significado único de "página além do teto do portal" (TJBA, TJMT,
    TJPA, TJPB, TJPE, TJRO e Falcão): erro antes de qualquer requisição, porque o portal
    responde com erro ou repete a última página. ``range`` crescente não é
    percorrido. Com ``paginas=None``, quem baixa avisa e para no teto (ver o
    ``teto`` de :func:`baixar_paginas_pedidas`).

    Raises:
        ValueError: Quando a maior página pedida passa de ``teto``.
    """
    if paginas is not None and (maior := maior_pagina(paginas)) > teto:
        raise ValueError(
            f"{tribunal}: o portal só entrega {_as_primeiras_paginas(teto)} de uma busca, e foi pedida "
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
            f"{tribunal}: a busca tem {n_pags} páginas, e o portal só entrega {_as_primeiras_paginas(teto)}; "
            "as demais não foram baixadas. Restrinja a busca para alcançá-las."
        )
    return teto
