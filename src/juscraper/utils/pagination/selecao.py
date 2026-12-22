"""A seleção ``paginas`` (:class:`Paginas`, opaca) e os únicos helpers que leem o interior dela."""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain, islice, pairwise
from typing import TypeGuard, overload

from ...core.avisos import listar_com_resto

_PAGINAS_FORA_NO_AVISO = 5


@dataclass(frozen=True, slots=True, repr=False)
class Paginas:
    """A seleção ``paginas`` normalizada, opaca: só os helpers deste módulo a leem.

    É o que :attr:`juscraper.schemas.PaginasMixin.paginas_normalizadas` devolve
    (``None`` continua valendo todas as páginas). Não tem ``__iter__``,
    ``__len__``, índice nem ``in``: o laço, ``max``, ``list`` ou ``.start``
    escrito à mão no raspador é erro no mypy e ``TypeError`` ao rodar, e os
    contratos, que passam pela API pública com ``paginas`` explícito, o pegam.
    O contrato comum (página repetida uma vez só, página além do total no log
    do tribunal, ``range`` cortado sem ser percorrido, passo respeitado) fica
    nos helpers: :func:`baixar_paginas_pedidas`, :func:`paginas_no_intervalo`,
    :func:`menor_pagina`, :func:`maior_pagina`, :func:`paginas_unicas` e
    :func:`pagina_pedida`. Caso novo entra aqui, não no raspador.
    """

    _pedidas: range | tuple[int, ...]

    def __repr__(self) -> str:
        """``Paginas([3, 5])`` ou ``Paginas(range(1, 4))``, como a seleção foi pedida."""
        pedidas = self._pedidas
        return f"Paginas({pedidas if isinstance(pedidas, range) else list(pedidas)})"


SelecaoBruta = Paginas | range | list[int] | tuple[int, ...] | int | None


@overload
def selecao_de_paginas(paginas: None) -> None: ...


@overload
def selecao_de_paginas(paginas: Paginas | range | list[int] | tuple[int, ...] | int) -> Paginas: ...


def selecao_de_paginas(paginas: SelecaoBruta) -> Paginas | None:
    """``paginas`` como :class:`Paginas`: o inteiro ``n`` vira ``range(1, n + 1)``; ``None`` fica ``None``.

    Não valida (página >= 1, seleção não vazia): isso é do ``PaginasMixin``.
    """
    if paginas is None or isinstance(paginas, Paginas):
        return paginas
    if isinstance(paginas, int):
        return Paginas(range(1, paginas + 1))
    return Paginas(paginas if isinstance(paginas, range) else tuple(paginas))


def _pedidas(paginas: SelecaoBruta) -> range | tuple[int, ...] | None:
    """As páginas guardadas em ``paginas``.

    Aceita também ``list``/``range``/``int``, para a função de download chamada
    direto, sem passar pelo schema (testes de unidade).
    """
    selecao = selecao_de_paginas(paginas)
    # O módulo dono do tipo é o único que lê o interior.
    return None if selecao is None else selecao._pedidas  # noqa: SLF001 - ver acima  # pylint: disable=protected-access


def _pedidas_obrigatorias(paginas: Paginas, helper: str) -> range | tuple[int, ...]:
    """As páginas de uma seleção que não pode ser ``None`` (todas)."""
    pedidas = _pedidas(paginas)
    if pedidas is None:
        raise TypeError(f"{helper}: paginas=None não lista páginas; trate o None antes.")
    return pedidas


def _unicas(pedidas: range | tuple[int, ...]) -> Sequence[int]:
    """Sem repetição, na ordem pedida; o ``range`` volta como veio, porque não repete."""
    return pedidas if isinstance(pedidas, range) else list(dict.fromkeys(pedidas))


def _range_crescente(paginas: range | tuple[int, ...]) -> TypeGuard[range]:
    """``range`` crescente, cortado pelos limites sem ser percorrido."""
    return isinstance(paginas, range) and paginas.step > 0


def menor_pagina(paginas: Paginas | None) -> int:
    """A página a pedir primeiro quando o total só vem numa resposta: a menor pedida, ou 1 com ``None``.

    Se ela passa do total, as demais também passam, e
    :func:`paginas_no_intervalo` descarta todas sem novo pedido. ``range``
    crescente não é percorrido.
    """
    pedidas = _pedidas(paginas)
    if pedidas is None:
        return 1
    if _range_crescente(pedidas):
        return pedidas.start
    return min(pedidas)


def maior_pagina(paginas: Paginas) -> int:
    """A maior página pedida, sem percorrer o ``range`` crescente.

    Para o laço que precisa saber até onde ir antes de ler o total: o cursor
    que só avança (PDPJ, DataJud) e a validação do payload antes da primeira
    requisição (STF).
    """
    pedidas = _pedidas_obrigatorias(paginas, "maior_pagina")
    if _range_crescente(pedidas):
        return pedidas[-1]
    return max(pedidas)


def paginas_unicas(paginas: Paginas) -> Sequence[int]:
    """As páginas pedidas na ordem pedida, cada uma uma vez só, na posição em que aparece primeiro.

    Para a seleção que não é cortada pelo total com
    :func:`paginas_no_intervalo` (o cursor do DataJud, que conta as páginas
    pedidas antes de saber o total), e para guardar a seleção num checkpoint
    (STF). O ``range`` volta como veio, sem ser percorrido, porque não repete
    página.
    """
    return _unicas(_pedidas_obrigatorias(paginas, "paginas_unicas"))


def pagina_pedida(paginas: Paginas | None, pagina: int) -> bool:
    """Se ``pagina`` está na seleção (``None``: todas estão).

    Para o cursor que só avança (DataJud, PDPJ), que percorre as páginas de
    1 até :func:`maior_pagina` e guarda só as pedidas.
    """
    pedidas = _pedidas(paginas)
    return pedidas is None or pagina in pedidas


def paginas_no_intervalo(paginas: Paginas | None, n_pags: int, *, tribunal: str, avisar: bool = True) -> list[int]:
    """As páginas pedidas dentro de ``1..n_pags``, na ordem pedida e sem repetição; as demais vão para o log.

    ``paginas=None`` vale todas, de 1 a ``n_pags``. Uma página repetida é
    baixada uma vez só, na posição em que aparece primeiro. A busca vazia
    (``n_pags=0``) não tem página a baixar nem a avisar.

    As páginas de fora saem num aviso só, no logger do tribunal
    (``juscraper.<sigla>``), onde já saía antes de o filtro virar helper:
    ``paginas=1000`` numa busca de 7 páginas gera uma linha, não 993.
    ``avisar=False`` não as registra: a conferência que antecede o laço, que
    registra as suas.
    """
    pedidas = _pedidas(paginas)
    if pedidas is None:
        return list(range(1, n_pags + 1))
    if n_pags == 0:
        return []
    if _range_crescente(pedidas):
        validas, primeiras_fora, n_fora = _range_no_intervalo(pedidas, n_pags)
    else:
        unicas = _unicas(pedidas)
        validas = [pagina for pagina in unicas if 1 <= pagina <= n_pags]
        fora = [pagina for pagina in unicas if not 1 <= pagina <= n_pags]
        primeiras_fora, n_fora = fora[:_PAGINAS_FORA_NO_AVISO], len(fora)
    if n_fora and avisar:
        _avisar_paginas_fora(primeiras_fora, n_fora, n_pags, tribunal)
    return validas


def identificar_selecao(paginas: Paginas | None) -> list[int] | dict[str, int] | None:
    """A seleção numa forma canônica e serializável em JSON, para a identidade de uma busca retomável.

    ``None`` fica ``None``; o ``range`` crescente vira ``{"inicio", "fim", "passo"}``,
    sem ser percorrido; a lista vira as páginas sem repetição, na ordem pedida.
    ``paginas=3`` e ``range(1, 4)`` dão o mesmo valor.
    """
    pedidas = _pedidas(paginas)
    if pedidas is None:
        return None
    if isinstance(pedidas, range):
        return {"inicio": pedidas.start, "fim": pedidas.stop, "passo": pedidas.step}
    return list(_unicas(pedidas))


def descrever_paginas(paginas: Sequence[int]) -> str:
    """Páginas para uma mensagem, num texto que vale como ``paginas=``.

    A sequência crescente sem saltos de três páginas ou mais sai
    ``"range(2, 8241)"``; as demais saem como lista, ``"[2, 5, 9]"``. Usado na
    mensagem do ``ColetaParcialError`` dos raspadores paginados, em que
    ``paginas=None`` pode deixar milhares de páginas por baixar.
    """
    contiguas = (
        len(paginas) > 2
        and paginas[-1] - paginas[0] == len(paginas) - 1
        and all(seguinte - pagina == 1 for pagina, seguinte in pairwise(paginas))
    )
    return f"range({paginas[0]}, {paginas[-1] + 1})" if contiguas else str(list(paginas))


def _avisar_paginas_fora(primeiras: list[int], n_fora: int, n_pags: int, tribunal: str) -> None:
    """Um aviso só com as primeiras páginas fora de ``1..n_pags`` e quantas mais."""
    listadas = listar_com_resto([str(pagina) for pagina in primeiras], n_fora)
    rotulo = "página" if n_fora == 1 else "páginas"
    logging.getLogger(f"juscraper.{tribunal.lower()}").warning(
        "%s: %s %s fora do intervalo 1-%s", tribunal, rotulo, listadas, n_pags
    )


def _range_no_intervalo(paginas: range, n_pags: int) -> tuple[list[int], list[int], int]:
    """Corta um ``range`` crescente em ``1..n_pags`` sem percorrê-lo, como o ``PaginasMixin``.

    Devolve as páginas dentro, as primeiras de fora (para o aviso) e quantas
    ficaram de fora: ``paginas=10**7`` não custa mais que ``paginas=10``.
    """
    abaixo = len(range(paginas.start, min(paginas.stop, 1), paginas.step))
    ate_o_total = len(range(paginas.start, min(paginas.stop, n_pags + 1), paginas.step))
    validas = list(paginas[abaixo:ate_o_total])
    primeiras_fora = list(islice(chain(paginas[:abaixo], paginas[ate_o_total:]), _PAGINAS_FORA_NO_AVISO))
    return validas, primeiras_fora, len(paginas) - len(validas)
