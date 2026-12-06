"""A busca que o portal corta num teto, como :func:`~juscraper.utils.divisao_por_data.baixar_com_teto` a recebe.

O raspador declara aqui a busca (:class:`BuscaComTeto`, e :class:`ListaDoIndice`
no portal que responde com um índice de listas); a divisão por data, o laço
comum e os leitores do portal JSON ficam em :mod:`juscraper.utils.divisao_por_data`,
de onde estes nomes também se importam.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from juscraper.utils.pagination import Contagem, contagem_pelos_resultados

if TYPE_CHECKING:
    import pandas as pd

_Pagina = TypeVar("_Pagina")
# O corte proporcional (``BuscaComTeto.partes_do_corte``): cada parte mira 80% do alcance, e um corte faz no máximo
# 8 partes. Medido em 05/12/2026 com teto 200 e 10 por página (o Falcão), contra o corte ao meio: sem o máximo, a busca
# sem data inicial, fechada no piso de 1900, espalhava as partes por décadas vazias e chegava a pedir 1% a mais; com
# ele, poupa em média 3,8% dos pedidos e nunca pede mais. A margem de 80% poupou mais que ``ceil(total / alcance) + 1``.
_OCUPACAO_DO_CORTE = 0.8
_MAXIMO_DE_PARTES = 8


@dataclass(frozen=True)
class BuscaComTeto(Generic[_Pagina]):
    """O que a divisão por data precisa saber de uma busca e do portal que a corta.

    Recebida por :func:`~juscraper.utils.divisao_por_data.baixar_com_teto` e
    :func:`~juscraper.utils.divisao_por_data.baixar_dividindo_por_data`.

    Attributes:
        tribunal: Sigla, para os avisos e a barra de progresso.
        rotulo: Nome do filtro de data que divide a busca, sem sufixo (``"data_julgamento"``).
        teto: Quantos resultados o portal entrega de uma busca.
        por_pagina: Resultados por página.
        piso: Início das janelas quando a busca não tem data inicial.
        buscar: ``buscar(inicio, fim, pagina)`` pede a página 1-based da busca
            restrita à janela. As datas vão em ``AAAA-MM-DD``, com os dois
            limites inclusivos; ``None`` é o limite que quem chamou deixou
            aberto, e só aparece na busca original.
        contar_resultados: Lê numa página o total de resultados da busca;
            ``None`` quando a página não o traz (página de erro), e a coleta
            levanta :class:`~juscraper.core.exceptions.PaginaInesperadaError`.
        itens: A lista, mutável, dos resultados de uma página; ``None`` quando
            a página não é de resultados. Cada página baixada passa por
            :class:`~juscraper.utils.pagination.ConferenciaDePaginas`.
        chave: O identificador estável de um resultado; também confere que a
            página não repete outra da mesma janela.
        parse: Transforma páginas em DataFrame, para o resultado parcial.
        sleep_time: Segundos de espera entre requisições.
        contagem_para_no_teto: A contagem do portal para em ``teto``
            (ComunicaCNJ e TJPA), em vez de trazer o total inteiro. A janela com a
            contagem no teto pode ter mais resultados e é dividida, e os avisos
            dizem "pelo menos". Sem o total real, não há a conferência de que
            as janelas somam no máximo o dobro da busca: ``data_do_item``
            faz esse papel. O portal serve a última página parcial, e o
            alcance é o próprio teto.
        teto_da_contagem: Onde a contagem do portal para, quando acima de
            ``teto`` (Falcão: entrega os 200 primeiros e conta até 10000).
            Abaixo dele, a contagem é o total real, e a janela que passa do
            alcance é dividida como no portal que informa o total inteiro.
            Nele, a contagem não diz o total: os avisos dizem "pelo menos", e
            a conferência da soma das janelas não vale para a busca com essa
            contagem, como em ``contagem_para_no_teto``. ``None`` quando a
            contagem não para (ou para em ``teto``).
        data_do_item: A data do filtro num resultado, ou ``None`` quando ele
            não a traz. Com ela, o item da primeira página de uma janela
            criada pela divisão que cai fora dela interrompe a coleta: o
            portal ignorou o filtro de data.
        nome_dos_itens: O que ``itens`` lista, para as mensagens do laço comum
            (:func:`~juscraper.utils.divisao_por_data.baixar_com_teto`).
        paginas_declaradas: Lê numa página os totais de páginas que o portal
            declara, conferidos com a contagem no laço comum (``totais_links``
            de :func:`~juscraper.utils.pagination.contagem_pelos_resultados`).
        anunciar_divisao: Se a primeira divisão emite o ``UserWarning`` com o
            total e as requisições da coleta. ``False`` na retomada de uma coleta
            dividida, que já o emitiu: o número seria o da busca inteira, não o
            do que falta.
        nota_da_divisao: Frase do portal acrescentada ao fim desse aviso
            (Falcão: o bloqueio de IP de horas e a ``retomada``).
        lista_acima_do_teto: Se o portal lista os primeiros resultados da busca
            que passa do teto. ``False`` quando ele só dá a contagem, sem lista
            nenhuma (TJMG, "muitos resultados (N)"): o dia que sozinho passa do
            teto não é baixado, com ``UserWarning``, e os avisos não falam em
            baixar até o teto.
        listas_da_janela: Para o portal que responde à busca, ou à janela,
            com um índice de listas em vez da lista: lê na primeira página as
            listas a baixar, cada uma uma função que pede a página (1-based)
            dela; :class:`ListaDoIndice` dá nome à lista, para as mensagens.
            ``None`` quando a página já é a lista; ``[]`` quando o índice não
            tem lista a pedir, e a janela não pede mais nada. Levanta quando a
            página não é índice nem lista (a recusa do portal, no laço comum).
            A página do índice não entra no resultado: ``contar_resultados``
            lê nela o total que decide a divisão, e cada lista é contada e
            conferida na página 1 dela, como uma janela, inclusive pela
            ``data_do_item`` nas janelas que a divisão criou. As listas somam
            o total do índice, ou menos quando só parte do que ele conta é
            pedida. No laço comum
            (:func:`~juscraper.utils.divisao_por_data.baixar_com_teto`), ``paginas`` vale
            para cada lista. Com ``retomada``, cada lista grava na sua parte
            da pasta, pelo nome da :class:`ListaDoIndice` (ou pela posição no
            índice), e a lista completa não é pedida de novo.
        recusas: As exceções com que o portal recusa a busca, que no laço
            comum sobem como vieram da página 1 de uma lista, sem virar
            ``ColetaParcialError`` com as listas anteriores: como na página 1
            da busca, quem chamou refaz a busca com outros filtros.
        corte_proporcional: Se a janela acima do alcance com o total real
            (a contagem que não parou) é cortada de uma vez em partes de
            mesmo tamanho em dias, tantas quantas deixam cada uma com cerca
            de 80% do alcance, até oito (:meth:`partes_do_corte`). A janela com a
            contagem parada, de total desconhecido, é partida ao meio. ``False``
            parte ao meio toda janela, como antes do corte proporcional: é a
            regra da pasta de retomada dividida por essa versão, que refaz as
            mesmas janelas.
    """

    tribunal: str
    rotulo: str
    teto: int
    por_pagina: int
    piso: date
    buscar: Callable[[str | None, str | None, int], _Pagina]
    contar_resultados: Callable[[_Pagina], int | None]
    itens: Callable[[_Pagina], list | None]
    chave: Callable[[Any], Hashable]
    parse: Callable[[list[_Pagina]], pd.DataFrame]
    sleep_time: float
    contagem_para_no_teto: bool = False
    teto_da_contagem: int | None = None
    data_do_item: Callable[[Any], date | None] | None = None
    nome_dos_itens: str = "resultados"
    paginas_declaradas: Callable[[_Pagina], Iterable[int]] | None = None
    anunciar_divisao: bool = True
    nota_da_divisao: str = ""
    lista_acima_do_teto: bool = True
    listas_da_janela: Callable[[_Pagina], list[Callable[[int], _Pagina]] | None] | None = None
    recusas: tuple[type[Exception], ...] = ()
    corte_proporcional: bool = True

    def __post_init__(self) -> None:
        """Sem total real, a conferência da soma não vale: ``data_do_item`` é a trava contra o filtro ignorado."""
        if self._contagem_para_em is not None and self.data_do_item is None:
            raise TypeError("BuscaComTeto: contagem_para_no_teto ou teto_da_contagem exige data_do_item.")

    @property
    def _contagem_para_em(self) -> int | None:
        """Onde a contagem do portal para (``teto`` ou ``teto_da_contagem``); ``None`` quando ela não para."""
        return self.teto if self.contagem_para_no_teto else self.teto_da_contagem

    @property
    def alcance(self) -> int:
        """Quantos resultados as páginas inteiras dentro do teto alcançam (9.990 com 30 por página).

        Com a contagem que para no teto, o portal serve a última página
        parcial (ComunicaCNJ), e o alcance é o teto.
        """
        if self.contagem_para_no_teto:
            return self.teto
        return self.teto - self.teto % self.por_pagina

    def passa_do_alcance(self, total: int) -> bool:
        """Se a janela de ``total`` resultados pode ter mais do que o portal entrega, e precisa ser dividida."""
        return total >= self.teto if self.contagem_para_no_teto else total > self.alcance

    def contagem_parou(self, total: int) -> bool:
        """Se a contagem ``total`` parou onde o portal deixa de contar, e o total real é desconhecido."""
        limite = self._contagem_para_em
        return limite is not None and total >= limite

    def descrever(self, total: int) -> str:
        """``total`` para os avisos: "pelo menos 10000" quando a contagem parou."""
        return f"pelo menos {total}" if self.contagem_parou(total) else str(total)

    def partes_do_corte(self, total: int) -> int:
        """Em quantas partes o corte proporcional divide a janela de ``total`` resultados acima do alcance.

        Cada parte fica, na distribuição uniforme, com cerca de 80% do
        alcance: a margem absorve a desigualdade entre os dias, e a parte que
        ainda passa dele é cortada de novo. De duas a oito partes: o máximo
        limita as partes vazias quando os resultados ocupam só um trecho da
        janela (a busca sem data inicial, fechada em ``piso``).
        """
        return min(_MAXIMO_DE_PARTES, max(2, math.ceil(total / (_OCUPACAO_DO_CORTE * self.alcance))))

    def paginas_ao_alcance(self, total: int) -> int:
        """Quantas páginas de uma busca de ``total`` resultados o portal entrega."""
        return math.ceil(min(total, self.alcance) / self.por_pagina)

    def n_itens(self, pagina: _Pagina) -> int | None:
        """Quantos itens tem a página; ``None`` quando ela não é de resultados."""
        itens = self.itens(pagina)
        return None if itens is None else len(itens)

    def itens_da_pagina(self, pagina: _Pagina) -> tuple[int, list[Hashable]] | None:
        """Quantos itens tem a página e o identificador de cada um, numa leitura só.

        ``None`` quando a página não é de resultados. É o gancho ``itens_da_pagina`` de
        :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`.
        """
        itens = self.itens(pagina)
        return None if itens is None else (len(itens), [self.chave(item) for item in itens])

    def contagem(self, pagina: _Pagina) -> Contagem[int]:
        """Os totais da busca, lidos na primeira página do laço comum e conferidos com os itens dela."""
        return contagem_pelos_resultados(
            self.contar_resultados(pagina),
            resultados_por_pagina=self.por_pagina,
            totais_links=self.paginas_declaradas(pagina) if self.paginas_declaradas else (),
            tribunal=self.tribunal,
            n_linhas=self.n_itens(pagina),
        )


@dataclass(frozen=True)
class ListaDoIndice(Generic[_Pagina]):
    """Uma lista do índice (``BuscaComTeto.listas_da_janela``) com nome, para as mensagens da coleta parcial.

    Chamada como a função que embrulha: ``lista(pagina)`` pede a página (1-based) dela.
    """

    nome: str
    pedir: Callable[[int], _Pagina]

    def __call__(self, pagina: int) -> _Pagina:
        """A página (1-based) da lista."""
        return self.pedir(pagina)
