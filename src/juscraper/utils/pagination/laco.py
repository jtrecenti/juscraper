"""O laço de páginas comum dos raspadores, com coleta parcial e conferência."""
from __future__ import annotations

import time
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Generic, TypeVar

from tqdm import tqdm

from ...core.exceptions import ColetaParcialError
from .conferencia import ConferenciaDePaginas
from .selecao import Paginas, descrever_paginas, menor_pagina, paginas_no_intervalo
from .teto import limitar_ao_teto, recusar_alem_do_teto

if TYPE_CHECKING:
    import pandas as pd

_Pagina = TypeVar("_Pagina")


def mensagem_de_coleta_parcial(tribunal: str, faltando: Sequence[int], n_baixadas: int, exc: Exception) -> str:
    """O texto padrão do ``ColetaParcialError`` de :func:`baixar_paginas_pedidas`.

    Diz a página que falhou, quantas vieram e as que faltam num texto que vale
    como ``paginas=`` (:func:`descrever_paginas`). O raspador que precisa de
    mais (o bloqueio do WAF no TJTO) acrescenta ao fim.
    """
    return (
        f"{tribunal}: a página {faltando[0]} falhou ({exc!r}), e a busca parou. "
        f"As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
        f"faltam as páginas {descrever_paginas(faltando)}, que podem ser pedidas de novo com paginas=."
    )


def _exigir_n_itens(n_itens: object, chaves: object, contar_resultados: object) -> None:
    """``chaves`` e ``contar_resultados`` só servem à conferência, que só existe com ``n_itens``."""
    if n_itens is None and (chaves is not None or contar_resultados is not None):
        raise TypeError("baixar_paginas_pedidas: 'chaves' e 'contar_resultados' exigem 'n_itens'.")


def _conferencia_da_busca(
    tribunal: str,
    n_pags: int,
    first: _Pagina,
    contar_resultados: Callable[[_Pagina], int | None] | None,
    itens: str,
) -> ConferenciaDePaginas:
    """A conferência de :func:`baixar_paginas_pedidas`, com o total de resultados lido na primeira resposta."""
    n_resultados = None if contar_resultados is None else contar_resultados(first)
    return ConferenciaDePaginas(tribunal, n_pags=n_pags, n_resultados=n_resultados, itens=itens)


def _conferidor(
    conferencia: ConferenciaDePaginas,
    n_itens: Callable[[_Pagina], int | None] | None,
    chaves: Callable[[_Pagina], Iterable[Hashable]] | None,
) -> Callable[[int, _Pagina], None]:
    """A conferência de cada página de :func:`baixar_paginas_pedidas`; sem ``n_itens``, não confere nada."""

    def conferir(pagina: int, conteudo: _Pagina) -> None:
        if n_itens is None:
            return
        # ``chaves`` só lê a página reconhecida: a de outro tipo levanta pela contagem ``None``.
        contados = n_itens(conteudo)
        conferencia.conferir(pagina, contados, chaves=() if chaves is None or contados is None else chaves(conteudo))

    return conferir


def _conferir_primeira(
    conferir: Callable[[int, _Pagina], None], inicial: int, first: _Pagina, validas: list[int], *, fixa: bool
) -> None:
    """Confere a página da primeira requisição, se ela está entre as ``validas``.

    A página 1 ``fixa`` (a ``pagina_1``) é conferida também quando não foi
    pedida: está sempre dentro do total, e as chaves dela pegam a página que a
    repete.
    """
    if fixa or inicial in validas:
        conferir(inicial, first)


def baixar_paginas_pedidas(  # noqa: PLR0913 - laço comum; ganchos de página fixa, teto, coleta parcial e conferência
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contar_paginas: Callable[[_Pagina], int],
    *,
    tribunal: str,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    sleep_time: float = 0.0,
    teto: int | None = None,
    pagina_1: _Pagina | None = None,
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None,
    n_itens: Callable[[_Pagina], int | None] | None = None,
    chaves: Callable[[_Pagina], Iterable[Hashable]] | None = None,
    itens: str = "resultados",
    contar_resultados: Callable[[_Pagina], int | None] | None = None,
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    A menor página pedida sai primeiro, e ``contar_paginas`` lê nela o total. As demais saem na ordem pedida, uma vez
    cada, com ``sleep_time`` antes de cada requisição, e as além do total vão
    para o log, sem requisição (ver :func:`paginas_no_intervalo`). O retorno
    traz só as páginas pedidas, na ordem pedida. Toda resposta, inclusive a
    primeira, sai de ``buscar``: é ali que entra a conferência do tipo da
    página (:func:`exigir_pagina`). A exceção é ``pagina_1``, a do portal
    que abre a busca na página 1.

    Com ``n_itens``, cada página dentro do total passa por
    :meth:`ConferenciaDePaginas.conferir` logo depois de chegar (a primeira,
    antes de qualquer outra requisição): a que não é de resultados, a que vem
    sem item dentro do total e, com ``chaves``, a que repete outra levantam,
    em vez de virar coleta menor sem erro. A página reprovada depois da
    primeira é uma falha como a de ``buscar`` (``ler_parcial``).

    Args:
        paginas: A seleção; ``None`` baixa todas.
        buscar: Baixa uma página (1-based).
        contar_paginas: Lê o total de páginas na resposta da primeira
            requisição; levanta quando a contagem falta
            (:func:`resolve_total_pages`).
        tribunal: Sigla, para o log, a barra de progresso e as mensagens.
        ler_parcial: Lê as páginas baixadas no DataFrame que o raspador
            devolveria com elas. A falha de ``buscar`` depois de alguma página
            pedida já baixada levanta
            :class:`~juscraper.core.exceptions.ColetaParcialError` com esse
            DataFrame: o trabalho feito não se perde. Obrigatório, para que
            nenhum portal novo fique sem a coleta parcial.
        sleep_time: Segundos de espera antes de cada requisição depois da primeira.
        teto: A última página que o portal entrega. A página pedida além dela
            levanta ``ValueError`` antes de qualquer requisição
            (:func:`recusar_alem_do_teto`); com ``paginas=None`` e total
            acima do teto, ``UserWarning`` e o download para nele.
        pagina_1: A página 1, já baixada por quem abriu a busca nela (TJGO,
            TJMG, TJPE, TJRJ, TJRR e TRF3). O total é lido nela, e ``buscar``
            só é chamado para as demais páginas pedidas dentro do total: a
            menor pedida, se passa do total, vai para o log sem requisição.
            Com ``n_itens``, ela é conferida mesmo quando não foi pedida,
            para que ``chaves`` pegue a página que a repete.
        mensagem_parcial: ``mensagem_parcial(faltando, n_baixadas, exc)``, o
            texto do ``ColetaParcialError``; o padrão é
            :func:`mensagem_de_coleta_parcial`.
        n_itens: Itens de uma página; ``None`` quando ela não é página de
            resultados nem o aviso de busca vazia, que conta ``0``.
        chaves: Identificadores dos itens de uma página. Exige ``n_itens``, e
            só é chamado quando ``n_itens`` não devolve ``None``.
        itens: O que ``n_itens`` conta, para a mensagem.
        contar_resultados: Lê na resposta da primeira requisição o total de
            resultados da busca (``n_resultados`` de
            :class:`ConferenciaDePaginas`). Com ele, também a página 1 de uma
            busca de página única com resultados tem de trazer item. Exige
            ``n_itens``.

    Raises:
        ColetaParcialError: Quando uma página falha depois de outra pedida já
            baixada. ``resultado`` traz as baixadas, lidas
            por ``ler_parcial`` na ordem pedida (a da primeira requisição, se
            ela vinha depois da que falhou, entra no fim); ``falhas`` tem um
            item ``(None, None, exc)``; ``__cause__`` é a falha.
        ValueError: Com ``teto``, quando a maior página pedida passa dele.
        Exception: A falha de ``buscar``, como veio, na primeira requisição
            ou sem página pedida baixada.
        PaginaInesperadaError: Com ``n_itens``, nos casos de
            :meth:`ConferenciaDePaginas.conferir`.
        TypeError: ``chaves`` ou ``contar_resultados`` sem ``n_itens``.
    """
    _exigir_n_itens(n_itens, chaves, contar_resultados)
    if teto is not None:
        recusar_alem_do_teto(paginas, teto, tribunal=tribunal)
    if pagina_1 is None:
        inicial = menor_pagina(paginas)
        first = buscar(inicial)
    else:
        inicial, first = 1, pagina_1
    n_pags = contar_paginas(first)
    if teto is not None:
        n_pags = limitar_ao_teto(paginas, n_pags, teto, tribunal=tribunal)
    validas = paginas_no_intervalo(paginas, n_pags, tribunal=tribunal)
    conferencia = _conferencia_da_busca(tribunal, n_pags, first, contar_resultados, itens)
    conferir = _conferidor(conferencia, n_itens, chaves)
    _conferir_primeira(conferir, inicial, first, validas, fixa=pagina_1 is not None)
    parcial = _Parcial(mensagem_parcial or partial(mensagem_de_coleta_parcial, tribunal), ler_parcial, inicial, first)
    resultados: list[_Pagina] = []
    barra = tqdm(validas, desc=f"Baixando páginas {tribunal}", disable=len(validas) <= 1)
    for posicao, pagina in enumerate(barra):
        if pagina == inicial:
            resultados.append(first)
            continue
        if sleep_time:
            time.sleep(sleep_time)
        try:
            conteudo = buscar(pagina)
            conferir(pagina, conteudo)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            parcial.levantar(resultados, validas[posicao:], exc)
            raise
        resultados.append(conteudo)
    return resultados


@dataclass(frozen=True)
class _Parcial(Generic[_Pagina]):
    """A coleta parcial de :func:`baixar_paginas_pedidas`: a página da primeira requisição e os ganchos."""

    mensagem: Callable[[list[int], int, Exception], str]
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    inicial: int
    first: _Pagina

    def levantar(self, resultados: list[_Pagina], restantes: list[int], exc: Exception) -> None:
        """Levanta o ``ColetaParcialError`` da falha da página ``restantes[0]``, se houver o que guardar.

        A página da primeira requisição, se ainda viria em ``restantes``, entra
        no fim das baixadas e sai das que faltam. Sem página baixada, ou
        quando ``ler`` falha ao ler as baixadas, volta sem levantar, e quem
        chamou relança ``exc`` (no segundo caso, com uma nota da falha da
        leitura): a falha da página não fica escondida atrás da do parse.

        Raises:
            ColetaParcialError: Com alguma página baixada, lida por ``ler``.
        """
        baixadas = [*resultados, self.first] if self.inicial in restantes else resultados
        if not baixadas:
            return
        try:
            resultado = self.ler(baixadas)
        except Exception as erro_de_leitura:  # noqa: BLE001 - qualquer falha do parse; quem chamou relança a da página
            exc.add_note(
                f"As {len(baixadas)} página(s) baixadas antes não puderam ser lidas ({erro_de_leitura!r}); "
                "o resultado parcial se perdeu."
            )
            return
        faltando = [pagina for pagina in restantes if pagina != self.inicial]
        mensagem = self.mensagem(faltando, len(baixadas), exc)
        raise ColetaParcialError(mensagem, resultado=resultado, falhas=[(None, None, exc)]) from exc
