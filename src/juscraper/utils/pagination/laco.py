"""O laço de páginas comum dos raspadores, com coleta parcial e conferência."""
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Generic, TypeVar

from tqdm import tqdm

from ...core.exceptions import ColetaParcialError
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .contagem import Contagem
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


def _conferidor(
    conferencia: ConferenciaDePaginas, itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
) -> Callable[[int, _Pagina], None]:
    """A conferência de cada página de :func:`baixar_paginas_pedidas`; sem ``itens_da_pagina``, não confere nada."""

    def conferir(pagina: int, conteudo: _Pagina) -> None:
        if itens_da_pagina is None:
            return
        conferencia.conferir_itens(pagina, itens_da_pagina(conteudo))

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
    contagem: Contagem | Callable[[_Pagina], Contagem],
    *,
    tribunal: str,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    sleep_time: float,
    teto: int | None = None,
    pagina_1: _Pagina | None = None,
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None = None,
    itens: str = "resultados",
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    A menor página pedida sai primeiro, e ``contagem`` lê nela os totais. As demais saem na ordem pedida, uma vez
    cada, com ``sleep_time`` antes de cada requisição, e as além do total vão
    para o log, sem requisição (ver :func:`paginas_no_intervalo`). O retorno
    traz só as páginas pedidas, na ordem pedida. Toda resposta, inclusive a
    primeira, sai de ``buscar``: é ali que entra a conferência do tipo da
    página (:func:`exigir_pagina`). A exceção é ``pagina_1``, a do portal
    que abre a busca na página 1.

    Com ``itens_da_pagina``, cada página dentro do total passa por
    :meth:`ConferenciaDePaginas.conferir` logo depois de chegar (a primeira,
    antes de qualquer outra requisição): a que não é de resultados, a que vem
    sem item dentro do total e a que repete outra levantam, em vez de virar
    coleta menor sem erro. Com o tamanho de página na ``Contagem``
    (``resultados_por_pagina``, que :func:`contagem_pelos_resultados` guarda),
    a página 1 de uma busca de várias páginas, quando é conferida, tem de vir
    cheia (:func:`exigir_pagina_cheia`). A página reprovada depois da
    primeira é uma falha como a de ``buscar`` (``ler_parcial``).

    Args:
        paginas: A seleção; ``None`` baixa todas.
        buscar: Baixa uma página (1-based).
        contagem: Lê na primeira resposta a :class:`Contagem` (totais de
            páginas e de resultados) e levanta sem a contagem
            (:func:`contagem_pelos_resultados`); com ``pagina_1``, pode ser a
            ``Contagem`` já lida nela.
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
            Com ``itens_da_pagina``, ela é conferida mesmo quando não foi
            pedida, para que as chaves dela peguem a página que a repete.
        mensagem_parcial: ``mensagem_parcial(faltando, n_baixadas, exc)``, o
            texto do ``ColetaParcialError``; o padrão é
            :func:`mensagem_de_coleta_parcial`.
        itens_da_pagina: Lê numa página, numa leitura só, quantos itens ela
            traz e o identificador de cada um (``(n_itens, chaves)``, os
            argumentos de :meth:`ConferenciaDePaginas.conferir`); ``None``
            quando ela não é página de resultados nem o aviso de busca vazia,
            que conta ``0``. Chaves ``None`` e ``""`` (item sem o
            identificador) não contam, e ``()`` dispensa a conferência de
            repetição.
        itens: O que ``itens_da_pagina`` conta, para a mensagem.

    Raises:
        ColetaParcialError: Quando uma página falha depois de outra pedida já
            baixada. ``resultado`` traz as baixadas, lidas
            por ``ler_parcial`` na ordem pedida (a da primeira requisição, se
            ela vinha depois da que falhou, entra no fim); ``falhas`` tem um
            item ``(None, None, exc)``; ``__cause__`` é a falha.
        ValueError: Com ``teto``, quando a maior página pedida passa dele.
        Exception: A falha de ``buscar``, como veio, na primeira requisição
            ou sem página pedida baixada.
        PaginaInesperadaError: Com ``itens_da_pagina``, nos casos de
            :meth:`ConferenciaDePaginas.conferir`.
        TypeError: A ``Contagem`` já lida sem ``pagina_1``.
    """
    if isinstance(contagem, Contagem) and pagina_1 is None:
        raise TypeError("baixar_paginas_pedidas: a Contagem já lida exige 'pagina_1', a página em que foi lida.")
    if teto is not None:
        recusar_alem_do_teto(paginas, teto, tribunal=tribunal)
    if pagina_1 is None:
        inicial = menor_pagina(paginas)
        first = buscar(inicial)
    else:
        inicial, first = 1, pagina_1
    lida = contagem if isinstance(contagem, Contagem) else contagem(first)
    n_pags = lida.n_pags
    if teto is not None:
        n_pags = limitar_ao_teto(paginas, n_pags, teto, tribunal=tribunal)
    validas = paginas_no_intervalo(paginas, n_pags, tribunal=tribunal)
    conferencia = ConferenciaDePaginas(
        tribunal,
        n_pags=n_pags,
        n_resultados=lida.n_resultados,
        itens=itens,
        resultados_por_pagina=lida.resultados_por_pagina,
    )
    conferir = _conferidor(conferencia, itens_da_pagina)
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
        no fim das baixadas e sai das que faltam. O resto é
        :func:`levantar_coleta_parcial`.

        Raises:
            ColetaParcialError: Com alguma página baixada, lida por ``ler``.
        """
        baixadas = [*resultados, self.first] if self.inicial in restantes else resultados
        faltando = [pagina for pagina in restantes if pagina != self.inicial]
        levantar_coleta_parcial(self.ler, baixadas, exc, lambda: self.mensagem(faltando, len(baixadas), exc))


def levantar_coleta_parcial(
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    baixadas: list[_Pagina],
    exc: Exception,
    mensagem: Callable[[], str],
    falhas: list[tuple[str | None, str | None, Exception]] | None = None,
) -> None:
    """Levanta o ``ColetaParcialError`` da falha ``exc`` com as ``baixadas``, lidas por ``ler``, se houver alguma.

    A regra da coleta parcial, comum ao laço de páginas e à divisão por data:
    sem página baixada, ou quando ``ler`` falha ao ler as baixadas, volta sem
    levantar, e quem chamou relança ``exc`` (no segundo caso, com uma nota da
    falha da leitura): a falha da página não fica escondida atrás da do parse.

    Args:
        ler: Lê as páginas baixadas no DataFrame do ``resultado``.
        baixadas: As páginas baixadas antes da falha.
        exc: A falha, ``__cause__`` do erro.
        mensagem: O texto do erro, pedido só quando ele é levantado.
        falhas: O ``falhas`` do erro; o padrão é ``[(None, None, exc)]``.

    Raises:
        ColetaParcialError: Com alguma página baixada, lida por ``ler``.
    """
    if not baixadas:
        return
    try:
        resultado = ler(baixadas)
    except Exception as erro_de_leitura:  # noqa: BLE001 - qualquer falha do parse; quem chamou relança a da página
        exc.add_note(
            f"As {len(baixadas)} página(s) baixadas antes não puderam ser lidas ({erro_de_leitura!r}); "
            "o resultado parcial se perdeu."
        )
        return
    raise ColetaParcialError(mensagem(), resultado=resultado, falhas=falhas or [(None, None, exc)]) from exc
