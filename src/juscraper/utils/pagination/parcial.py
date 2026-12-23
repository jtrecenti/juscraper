"""A coleta parcial em memória: o ``ColetaParcialError`` com as páginas baixadas antes da falha, já lidas.

Com a pasta de ``retomada=``, o parcial é o que ela guarda
(:meth:`~juscraper.utils.pagination.Retomada.coleta_parcial`).
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, TypeVar

from ...common.selecao import descrever_paginas
from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro, falha_propaga, repetir_resolve

if TYPE_CHECKING:
    import pandas as pd

_Pagina = TypeVar("_Pagina")


def mensagem_de_coleta_parcial(tribunal: str, faltando: Sequence[int], n_baixadas: int, exc: Exception) -> str:
    """Texto padrão do ``ColetaParcialError`` de :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`."""
    return (
        f"{tribunal}: a página {faltando[0]} falhou ({descrever_erro(exc)}), e a busca parou. "
        f"As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
        f"faltam as páginas {descrever_paginas(faltando)}, que podem ser pedidas de novo com paginas=."
    )


def levantar_coleta_parcial(
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    baixadas: list[_Pagina],
    exc: Exception,
    mensagem: Callable[[], str],
    falhas: Sequence[tuple[str | None, str | None, Exception]] = (),
) -> None:
    """Levanta ``ColetaParcialError`` com ``ler(baixadas)`` se houver páginas e ``repetir_resolve(exc)``.

    A falha da leitura que propaga sobe no lugar de ``exc``; outra vira nota em ``exc``, que sobe sem o parcial.
    """
    if not baixadas or not repetir_resolve(exc):
        return
    try:
        resultado = ler(baixadas)
    except Exception as erro_de_leitura:
        if falha_propaga(erro_de_leitura):
            raise
        n = len(baixadas)
        exc.add_note(
            f"As {n} página(s) baixadas antes não puderam ser lidas ({descrever_erro(erro_de_leitura)}); "
            f"essas {n} página(s) não entram no resultado."
        )
        return
    raise ColetaParcialError(mensagem(), resultado=resultado, falhas=list(falhas) or [(None, None, exc)]) from exc
