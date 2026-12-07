"""Divisão de uma busca em janelas de data quando o portal corta os resultados num teto.

Para o portal que limita a quantidade de resultados: as janelas saem da
contagem que ele informa. O portal que limita o tamanho do intervalo de datas
(eSAJ, 1 ano) usa janelas fixas, em :func:`juscraper.utils.params.run_chunked_search`.

O raspador declara a busca uma vez (:class:`BuscaComTeto`, com
:func:`leitores_json` no portal JSON) e chama :func:`baixar_com_teto`, que
escolhe entre a divisão e o laço de páginas comum com os mesmos ganchos,
inclusive no portal cuja busca responde com um índice de listas (``listas_da_janela``).
"""
from __future__ import annotations

import functools
import math
import time
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Generic, TypedDict, TypeVar

import pandas as pd
from tqdm import tqdm

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    ContagemComTeto,
    Paginas,
    RespostaJson,
    avisar_contagem_no_teto,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    descrever_paginas,
    levantar_coleta_parcial,
    menor_pagina,
    mensagem_de_coleta_parcial,
    pagina_pedida,
    recusar_alem_do_teto,
)
from juscraper.utils.params import IntervaloDeDatas

_Pagina = TypeVar("_Pagina")
# Acrescentado ao aviso da primeira divisão quando a contagem para no teto e o total real é desconhecido.
_SEM_TOTAL = (
    " A contagem para no teto e não diz o total: um termo amplo pode render o teto em cada dia do intervalo,"
    " numa coleta muito longa."
)


class RespostaInesperadaDaDivisaoError(RuntimeError):
    """As contagens das janelas não condizem com a da busca: o portal ignora ou mudou o filtro de data.

    Sem esta trava, a divisão desceria até cada dia do intervalo, baixando o teto inteiro em todos.
    """


@dataclass(frozen=True)
class BuscaComTeto(Generic[_Pagina]):
    """O que :func:`baixar_dividindo_por_data` precisa saber de uma busca e do portal que a corta.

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
            (ComunicaCNJ, Falcão e TJPA), em vez de trazer o total inteiro. A janela com a
            contagem no teto pode ter mais resultados e é dividida, e os avisos
            dizem "pelo menos". Sem o total real, não há a conferência de que
            as janelas somam no máximo o dobro da busca: ``data_do_item``
            faz esse papel. O portal serve a última página parcial, e o
            alcance é o próprio teto.
        data_do_item: A data do filtro num resultado, ou ``None`` quando ele
            não a traz. Com ela, o item da primeira página de uma janela
            criada pela divisão que cai fora dela interrompe a coleta: o
            portal ignorou o filtro de data.
        nome_dos_itens: O que ``itens`` lista, para as mensagens do laço comum
            (:func:`baixar_com_teto`).
        paginas_declaradas: Lê numa página os totais de páginas que o portal
            declara, conferidos com a contagem no laço comum (``totais_links``
            de :func:`~juscraper.utils.pagination.contagem_pelos_resultados`).
        anunciar_divisao: Se a primeira divisão emite o ``UserWarning`` com o
            total e as requisições da coleta. ``False`` na retomada de uma coleta
            dividida, que já o emitiu: o número seria o da busca inteira, não o
            do que falta.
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
            pedida. No laço comum (:func:`baixar_com_teto`), ``paginas`` vale
            para cada lista.
        recusas: As exceções com que o portal recusa a busca, que no laço
            comum sobem como vieram da página 1 de uma lista, sem virar
            ``ColetaParcialError`` com as listas anteriores: como na página 1
            da busca, quem chamou refaz a busca com outros filtros.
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
    data_do_item: Callable[[Any], date | None] | None = None
    nome_dos_itens: str = "resultados"
    paginas_declaradas: Callable[[_Pagina], Iterable[int]] | None = None
    anunciar_divisao: bool = True
    lista_acima_do_teto: bool = True
    listas_da_janela: Callable[[_Pagina], list[Callable[[int], _Pagina]] | None] | None = None
    recusas: tuple[type[Exception], ...] = ()

    def __post_init__(self) -> None:
        """Sem total real, a conferência da soma não vale: ``data_do_item`` é a trava contra o filtro ignorado."""
        if self.contagem_para_no_teto and self.data_do_item is None:
            raise TypeError("BuscaComTeto: contagem_para_no_teto exige data_do_item.")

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

    def descrever(self, total: int) -> str:
        """``total`` para os avisos: "pelo menos 10000" quando a contagem parou no teto."""
        return f"pelo menos {total}" if self.contagem_para_no_teto and total >= self.teto else str(total)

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


class LeitoresJson(TypedDict):
    """Os leitores de :class:`BuscaComTeto` no portal JSON: ``BuscaComTeto(**leitores_json(_RESPOSTA), ...)``."""

    contar_resultados: Callable[[object], int | None]
    itens: Callable[[object], list | None]
    chave: Callable[[dict], Hashable]


def leitores_json(resposta: RespostaJson) -> LeitoresJson:
    """``contar_resultados``, ``itens`` e ``chave`` lidos nos caminhos de ``resposta``, os mesmos do laço comum."""
    return LeitoresJson(contar_resultados=resposta.n_resultados, itens=resposta.lista, chave=resposta.chave_de)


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


def baixar_com_teto(  # noqa: PLR0913 - ponto de entrada comum; primeira é a página que o raspador já abriu
    busca: BuscaComTeto[_Pagina],
    paginas: Paginas | None,
    inicio: str | None,
    fim: str | None,
    *,
    auto_chunk: bool,
    primeira: _Pagina | None = None,
) -> list[_Pagina]:
    """Baixa a busca dividindo-a por data (:func:`baixar_dividindo_por_data`) ou pelo laço de páginas comum.

    É o ponto de entrada de todo portal com teto que declara a
    :class:`BuscaComTeto`: a escolha entre a divisão e o laço comum fica
    aqui, e não no raspador. Com ``paginas=None`` e ``auto_chunk``, a busca é
    dividida quando passa do teto. Senão, as ``paginas`` saem de
    :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`, com os ganchos
    da ``busca``: a contagem e a conferência pelos ``itens`` e ``chave``, o
    teto (a página pedida além dele levanta ``ValueError``; com
    ``paginas=None``, o download para nele com ``UserWarning``) e
    ``busca.parse`` na coleta parcial. Com ``busca.contagem_para_no_teto``, a
    contagem no teto não diz se a busca passa dele: com ``paginas=None``, o
    aviso sai quando ela chega ao teto
    (:func:`~juscraper.utils.pagination.avisar_contagem_no_teto`). Sem
    ``busca.lista_acima_do_teto``, não há teto de páginas: o portal lista a
    busca inteira ou nada.

    Com ``busca.listas_da_janela``, a primeira página da busca é o índice e
    decide: com ``paginas=None`` e ``auto_chunk``, só a busca que passa do
    teto vai à divisão. No laço comum, ``listas_da_janela`` lê o índice antes
    da contagem (e levanta na página de recusa), e as ``paginas`` de cada
    lista saem uma lista depois da outra; o índice sem lista a pedir não baixa nada (com ``UserWarning``
    quando ele está no teto). A falha numa lista, com página de uma lista
    anterior já baixada, levanta ``ColetaParcialError`` com tudo o que veio.

    Args:
        busca: A busca e o portal que a corta.
        paginas: A seleção (1-based); ``None`` baixa todas.
        inicio: A data inicial da busca, em ``AAAA-MM-DD``; ``None`` ou vazia no limite aberto.
        fim: A data final, inclusiva, no mesmo formato.
        auto_chunk: Se a busca com ``paginas=None`` é dividida por data.
        primeira: A página 1 da busca, já baixada por quem a abriu; não é
            pedida de novo. Quem a baixa recusa antes a página pedida além do
            teto (:func:`~juscraper.utils.pagination.recusar_alem_do_teto`),
            para que o erro venha antes de qualquer requisição.

    Returns:
        As páginas baixadas, na ordem de :func:`baixar_dividindo_por_data` ou na ordem pedida.
    """
    buscar = functools.partial(busca.buscar, inicio, fim)
    if busca.listas_da_janela is None:
        if paginas is None and auto_chunk:
            return baixar_dividindo_por_data(busca, inicio, fim, primeira=primeira)
        return _LacoComum(busca, paginas).baixar_lista(buscar, primeira)
    # Com índice, a página 1 decide: só a busca que passa do teto vai à divisão; a que cabe, ao laço comum,
    # em que a falha numa lista guarda as anteriores.
    primeira = buscar(1) if primeira is None else primeira
    total = busca.contar_resultados(primeira)
    if paginas is None and auto_chunk and total is not None and busca.passa_do_alcance(total):
        return baixar_dividindo_por_data(busca, inicio, fim, primeira=primeira)
    listas = busca.listas_da_janela(primeira)  # antes da contagem: o gancho levanta na página que não é índice
    laco = _LacoComum(busca, paginas, total_do_indice=_exigir_total(busca, total, "da busca"))
    return laco.baixar_lista(buscar, primeira) if listas is None else laco.baixar_listas(listas)


class _LacoComum(Generic[_Pagina]):
    """O laço comum de :func:`baixar_com_teto`: a busca, ou cada lista do índice, com as ``paginas`` pedidas."""

    def __init__(
        self, busca: BuscaComTeto[_Pagina], paginas: Paginas | None, total_do_indice: int | None = None
    ) -> None:
        self.busca = busca
        self.paginas = paginas
        # Sem lista acima do teto, o portal lista a busca inteira ou nada: não há teto de páginas.
        self.teto = busca.paginas_ao_alcance(busca.teto) if busca.lista_acima_do_teto else None
        if self.teto is not None:
            recusar_alem_do_teto(paginas, self.teto, tribunal=busca.tribunal)
        # O total que o índice informou, que decide o teto; ``None`` sem índice, e a lista informa o seu.
        self.total_do_indice = total_do_indice
        self._no_teto = ContagemComTeto(busca.tribunal, busca.teto, busca.rotulo)

    def _contagem(self, pagina: _Pagina) -> Contagem[int]:
        lida = self.busca.contagem(pagina)
        if self.busca.contagem_para_no_teto:
            total = lida.n_resultados if self.total_do_indice is None else self.total_do_indice
            avisar_contagem_no_teto(self._no_teto, self.paginas, total, lida.n_pags)
        return lida

    def baixar_lista(
        self,
        buscar: Callable[[int], _Pagina],
        primeira: _Pagina | None,
        anteriores: list[_Pagina] | None = None,
        mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None,
        lida: Contagem[int] | None = None,
    ) -> list[_Pagina]:
        """As ``paginas`` de uma lista, a partir da ``primeira`` já baixada (ou da menor pedida, sem ela).

        ``lida`` é a contagem já lida na ``primeira``. A lista vazia aberta na
        ``primeira`` devolve a página 1, se pedida, sem pedir outra nem avisar
        das demais como fora do intervalo.
        """
        busca, baixadas = self.busca, anteriores or []
        contagem: Contagem[int] | Callable[[_Pagina], Contagem[int]] = self._contagem
        if primeira is not None:
            contagem = lida or self._contagem(primeira)
            if contagem.n_resultados == 0:
                _conferir(busca, ConferenciaDePaginas(busca.tribunal, n_pags=1, n_resultados=0), 1, primeira)
                return [primeira] if pagina_pedida(self.paginas, 1) else []
        return baixar_paginas_pedidas(
            self.paginas,
            buscar,
            contagem,
            tribunal=busca.tribunal,
            ler_parcial=lambda paginas: busca.parse([*baixadas, *paginas]),
            sleep_time=busca.sleep_time,
            teto=self.teto,
            pagina_1=primeira,
            mensagem_parcial=mensagem_parcial,
            itens_da_pagina=busca.itens_da_pagina,
            itens=busca.nome_dos_itens,
        )

    def baixar_listas(self, listas: list[Callable[[int], _Pagina]]) -> list[_Pagina]:
        """Baixa cada lista do índice, uma depois da outra; o índice sem lista não pede nada."""
        if not listas:
            self._avisar_sem_lista()
            return []
        nomes = [_nome_da_lista(lista, posicao, len(listas)) for posicao, lista in enumerate(listas)]
        baixadas: list[_Pagina] = []
        varias = len(listas) > 1
        for posicao, lista in enumerate(listas):
            seguintes = nomes[posicao + 1:]
            baixadas.extend(self._baixar_do_indice(lista, nomes[posicao], seguintes, baixadas, varias=varias))
        return baixadas

    def _avisar_sem_lista(self) -> None:
        """Avisa quando o índice sem lista a pedir está no teto: as listas podem ter sido cortadas nele."""
        busca, total = self.busca, self.total_do_indice or 0
        if busca.passa_do_alcance(total):
            avisar(
                f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e o portal só entrega os "
                f"{busca.alcance} primeiros; nenhum deles está nas listas pedidas, e o resultado sai vazio. Com "
                f"paginas=None e auto_chunk=True, a busca é dividida por {busca.rotulo} e baixada inteira."
            )

    def _baixar_do_indice(
        self,
        lista: Callable[[int], _Pagina],
        nome: str,
        seguintes: list[str],
        anteriores: list[_Pagina],
        *,
        varias: bool,
    ) -> list[_Pagina]:
        """Baixa uma lista do índice, a página 1 antes das demais; levanta a falha com o que veio antes dela.

        A página que falha encerra a coleta: as listas seguintes não são
        pedidas. ``paginas=`` vale para todas as listas, e a mensagem de uma
        lista entre várias não sugere pedir de novo só as que faltam.
        """
        busca = self.busca

        def mensagem(falhou: int, faltando: list[int] | None, n_baixadas: int, exc: Exception) -> str:
            faltam = "a lista inteira" if faltando is None else f"as páginas {descrever_paginas(faltando)}"
            texto = (
                f"{busca.tribunal}: a página {falhou} da lista {nome} falhou ({exc!r}), e a busca parou. "
                f"As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
                f"da lista {nome}, faltam {faltam}"
            )
            if not seguintes:
                return texto + "."
            return texto + f", e as listas seguintes, {', '.join(seguintes)}, não foram baixadas."

        def parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
            return mensagem(faltando[0], faltando, len(anteriores) + n_baixadas, exc)

        pagina = 1
        try:
            if busca.sleep_time:
                time.sleep(busca.sleep_time)
            primeira = lista(1)
            lida = self._contagem(primeira)
            # Sem página desta lista baixada, a que falha é a primeira requisição do laço, a menor pedida.
            pagina = menor_pagina(self.paginas)
            # Com uma lista só, o texto padrão, que sugere pedir de novo as páginas que faltam.
            return self.baixar_lista(lista, primeira, anteriores, parcial if varias else None, lida)
        except ColetaParcialError:
            raise
        except Exception as exc:  # vai para ColetaParcialError se uma lista anterior já trouxe páginas
            if not (pagina == 1 and isinstance(exc, busca.recusas)):
                texto = functools.partial(mensagem, pagina, None, len(anteriores), exc)
                levantar_coleta_parcial(busca.parse, anteriores, exc, texto)
            raise


def _nome_da_lista(lista: Callable[[int], Any], posicao: int, n_listas: int) -> str:
    """O nome da lista para as mensagens: o da :class:`ListaDoIndice`, ou a posição dela no índice."""
    return repr(lista.nome) if isinstance(lista, ListaDoIndice) else f"{posicao + 1} de {n_listas}"


def baixar_dividindo_por_data(
    busca: BuscaComTeto[_Pagina], inicio: str | None, fim: str | None, *, primeira: _Pagina | None = None
) -> list[_Pagina]:
    """Baixa todas as páginas de uma busca, dividindo-a por data quando ela passa do teto do portal.

    Para o portal que só entrega os ``busca.teto`` primeiros resultados e
    informa o total inteiro em toda página (10.000 no TJBA e no TJRO), ou que
    para a contagem no teto (ComunicaCNJ, Falcão e TJPA, ``busca.contagem_para_no_teto``). A
    primeira página da busca, pedida com ``inicio`` e ``fim`` como vieram
    (``AAAA-MM-DD`` ou ``None``), diz o total; ``primeira`` é essa página,
    quando quem chama já a baixou. Se ele cabe no teto, as demais
    páginas saem como numa busca comum. Se não cabe, a janela de data é
    partida ao meio e cada metade passa pelo mesmo teste, até caber; a divisão
    segue a contagem que o portal informa, não um tamanho fixo de janela.

    * A primeira divisão emite ``UserWarning`` com o total e o número
      aproximado de requisições da coleta que começa.
    * Ao dividir, o limite aberto vira ``busca.piso`` (início) ou a data de
      hoje (fim), sem novo pedido. O registro sem a data do filtro, ou fora desse intervalo,
      não entra em janela nenhuma: se as janelas somam menos que o total da
      busca original, um ``UserWarning`` ao fim diz os dois números.
    * As janelas saem da mais recente para a mais antiga. Cada uma traz os
      resultados na ordem do portal, mas a ordem entre janelas é a de data.
    * O dia que sozinho passa do teto não se divide: saem os primeiros
      resultados dele, até o teto, com ``UserWarning``. Quando
      ``por_pagina`` não divide o teto, vale a última página inteira dentro
      dele (``busca.alcance``).
    * Cada página baixada é conferida
      (:class:`~juscraper.utils.pagination.ConferenciaDePaginas`): a que não é
      de resultados (``busca.itens`` devolve ``None``), a que vem sem item
      dentro do total da janela e a que repete outra da mesma janela levantam.
    * Com divisão, o item que já veio numa janela anterior (``busca.chave``
      igual) é retirado da página em que reaparece. A repetição dentro de uma
      mesma janela é do portal e fica como veio. O portal segue indexando
      durante a coleta: a soma das janelas pode passar do total que a
      primeira página informou.

    A coleta parcial segue a regra do laço comum
    (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`), haja
    divisão ou não: a falha com página já baixada levanta
    ``ColetaParcialError`` com elas; sem página baixada, a falha sobe como
    veio.

    Raises:
        ColetaParcialError: Quando uma requisição falha depois de alguma
            página baixada. A coleta para ali; ``resultado`` traz
            ``busca.parse`` das páginas baixadas. Na busca dividida, a
            mensagem diz o intervalo de datas que falta, e ``falhas`` tem a
            janela que parou; na busca que não foi dividida, as páginas que
            faltam, que podem ser pedidas com ``paginas=``, como no laço
            comum, e ``falhas`` tem um item ``(None, None, excecao)``. Se
            ``busca.parse`` falha ao ler as baixadas, sobe a falha da página,
            com uma nota.
        RespostaInesperadaDaDivisaoError: Como causa do ``ColetaParcialError``,
            quando as janelas somam mais que o dobro do total da busca (salvo com
            ``busca.contagem_para_no_teto``), ou quando, com
            ``busca.data_do_item``, a primeira página de uma janela traz um
            resultado de fora dela.
        PaginaInesperadaError: Quando a primeira página de uma janela não traz
            a contagem, ou nos casos de ``ConferenciaDePaginas.conferir``;
            depois de a busca ter sido dividida, como causa do
            ``ColetaParcialError``.
        Exception: A falha de ``busca.buscar``, como veio, quando ainda não há
            página baixada.
    """
    coleta = _Coleta(busca, primeira)
    pendentes: list[IntervaloDeDatas] = [(_data(inicio), _data(fim))]
    while pendentes:
        janela = pendentes.pop()
        try:
            pendentes.extend(coleta.visitar(janela))
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            coleta.levantar_parcial(janela, (pendentes[0] if pendentes else janela)[0], exc)
            raise

    if coleta.soma_das_janelas < coleta.total_da_busca:
        # As duas contagens são as do índice; as listas baixadas dele podem somar menos (``listas_da_janela``).
        listas = (
            f" Essas são as contagens do índice; as listas baixadas das janelas somaram {coleta.soma_das_listas} "
            f"{busca.nome_dos_itens}."
            if coleta.soma_das_listas != coleta.soma_das_janelas
            else ""
        )
        avisar(
            f"{busca.tribunal}: a busca informou {busca.descrever(coleta.total_da_busca)} resultados, e as janelas de "
            f"{busca.rotulo} somaram {coleta.soma_das_janelas}. A diferença não foi baixada: é registro sem essa "
            f"data, com data fora do intervalo dividido, ou que saiu do índice do portal durante a coleta.{listas}"
        )
    return _sem_repetidos(busca, coleta.janelas)


class _Coleta(Generic[_Pagina]):
    """O andamento de uma coleta: as páginas baixadas, por janela, e as contagens da conferência final."""

    def __init__(self, busca: BuscaComTeto[_Pagina], primeira: _Pagina | None = None) -> None:
        self.busca = busca
        self.janelas: list[list[_Pagina]] = []
        # O total da busca original, conhecido na primeira divisão; zero enquanto ela não foi dividida.
        self.total_da_busca = 0
        # A soma das contagens das janelas baixadas, lidas como a da busca: no índice, quando há um.
        self.soma_das_janelas = 0
        # A soma das contagens das listas baixadas: o que veio, e não o que o índice contou.
        self.soma_das_listas = 0
        self._intervalo = IntervaloEntrePedidos()
        self._primeira = primeira
        # As páginas que faltam da lista em que a coleta parou, da que falhou à última ao alcance: a mensagem da
        # busca que não foi dividida. Sem índice, só há página baixada quando a falha é numa página seguinte.
        self._faltando: list[int] = []

    @property
    def dividiu(self) -> bool:
        """Se a busca já passou do alcance do portal e foi dividida."""
        return self.total_da_busca > 0

    def levantar_parcial(self, janela: IntervaloDeDatas, mais_antiga: date | None, exc: Exception) -> None:
        """Levanta o ``ColetaParcialError`` da falha ``exc`` na ``janela``, se já há página baixada.

        Na busca dividida, a mensagem diz o intervalo que falta, de
        ``mais_antiga`` (o início da janela pendente mais antiga) ao fim da
        ``janela``; na que não foi dividida, as páginas que faltam, como no
        laço comum (:func:`~juscraper.utils.pagination.mensagem_de_coleta_parcial`).
        Volta sem levantar quando não há o que guardar
        (:func:`~juscraper.utils.pagination.levantar_coleta_parcial`).
        """
        busca = self.busca
        baixadas = _sem_repetidos(busca, self.janelas)
        if not self.dividiu:
            levantar_coleta_parcial(busca.parse, baixadas, exc, lambda: self._mensagem_sem_divisao(len(baixadas), exc))
            return

        def mensagem() -> str:
            return (
                f"{busca.tribunal}: a coleta dividida por {busca.rotulo} parou na janela de {janela[0]} a "
                f"{janela[1]}: {exc!r}. O atributo .resultado do erro traz o que foi baixado, inclusive as "
                f"páginas já lidas dessa janela. Falta o intervalo de {mais_antiga} a {janela[1]}: repita a "
                f"busca com {busca.rotulo}_inicio e {busca.rotulo}_fim nessas datas e junte os resultados, "
                "retirando as linhas repetidas."
            )

        levantar_coleta_parcial(busca.parse, baixadas, exc, mensagem, falhas=[(str(janela[0]), str(janela[1]), exc)])

    def _mensagem_sem_divisao(self, n_baixadas: int, exc: Exception) -> str:
        """O texto do ``ColetaParcialError`` da busca que não foi dividida: as páginas que faltam, como no laço comum.

        Com ``busca.listas_da_janela``, as páginas são de uma lista, e o texto
        diz só que o resto dela e as listas seguintes não vieram. Quem chama
        com o índice (:func:`baixar_com_teto`, o TJPE) só chega aqui acima do
        teto, e a busca é dividida; o caso fica coberto sem depender disso.
        """
        busca = self.busca
        if busca.listas_da_janela is None:
            return mensagem_de_coleta_parcial(busca.tribunal, self._faltando, n_baixadas, exc)
        return (
            f"{busca.tribunal}: a busca parou numa lista do índice ({exc!r}). As {n_baixadas} página(s) baixadas "
            "antes estão, já lidas, no atributo .resultado do erro; o resto dessa lista e as listas seguintes não "
            "foram baixados."
        )

    def _pedir(self, buscar: Callable[[int], _Pagina], pagina: int) -> _Pagina:
        with self._intervalo.pedido(self.busca.sleep_time):
            return buscar(pagina)

    def _buscar_na(self, janela: IntervaloDeDatas) -> Callable[[int], _Pagina]:
        """``busca.buscar`` restrita à janela: pede a página (1-based) dela."""
        return lambda pagina: self.busca.buscar(_iso(janela[0]), _iso(janela[1]), pagina)

    def visitar(self, janela: IntervaloDeDatas) -> list[IntervaloDeDatas]:
        """Pede a primeira página da janela e a baixa inteira, ou devolve as janelas que a substituem."""
        busca = self.busca
        buscar = self._buscar_na(janela)
        guardada, self._primeira = self._primeira, None
        # A página já baixada, a da busca original, conta como o primeiro pedido do intervalo.
        primeira = self._pedir(buscar if guardada is None else lambda _: guardada, 1)
        total = _contar(busca, primeira, f"da janela de {janela[0]} a {janela[1]}")
        if self.dividiu:  # a busca de quem chamou não é conferida: só as janelas que a divisão criou
            _conferir_datas(busca, janela, primeira)
        filhas = _janelas_filhas(busca, janela, total)
        if filhas and not self.dividiu:
            self.total_da_busca = total
            if busca.anunciar_divisao:
                _anunciar_divisao(busca, total)
        # A janela vazia de uma busca dividida não tem o que devolver; a busca vazia devolve a sua página.
        # O dia acima do teto, no portal que não o lista, não tem o que baixar (``_janelas_filhas`` avisou).
        sem_lista = busca.passa_do_alcance(total) and not busca.lista_acima_do_teto
        if not (filhas or sem_lista or (not total and self.dividiu)):
            self._somar(total)
            self._baixar_janela(janela, buscar, primeira, total)
        return filhas

    def _somar(self, total: int) -> None:
        """Soma o total da janela baixada; levanta se as janelas passam do dobro da busca dividida."""
        busca = self.busca
        self.soma_das_janelas += total
        if self.dividiu and not busca.contagem_para_no_teto and self.soma_das_janelas > 2 * self.total_da_busca:
            raise RespostaInesperadaDaDivisaoError(
                f"{busca.tribunal}: as janelas de {busca.rotulo} já somam {self.soma_das_janelas} resultados, "
                f"mais que o dobro dos {self.total_da_busca} da busca. O portal não está aplicando o filtro "
                "de data como esperado, e a coleta foi interrompida."
            )

    def _baixar_janela(
        self, janela: IntervaloDeDatas, buscar: Callable[[int], _Pagina], primeira: _Pagina, total: int
    ) -> None:
        """Baixa a janela que cabe no teto: a lista dela, ou cada lista do índice (``busca.listas_da_janela``).

        O índice sem lista a pedir (``[]``) não pede nada, nem espera o intervalo.
        """
        self.janelas.append([])
        listas = self.busca.listas_da_janela(primeira) if self.busca.listas_da_janela else None
        if listas is None:
            self._baixar_lista(janela, buscar, primeira, total)
            return
        for buscar_lista in listas:
            primeira_da_lista = self._pedir(buscar_lista, 1)
            if self.dividiu:  # o índice não traz itens: a data é conferida na lista
                _conferir_datas(self.busca, janela, primeira_da_lista)
            onde = f"de uma lista da janela de {janela[0]} a {janela[1]}"
            self._baixar_lista(janela, buscar_lista, primeira_da_lista, _contar(self.busca, primeira_da_lista, onde))

    def _baixar_lista(
        self, janela: IntervaloDeDatas, buscar: Callable[[int], _Pagina], primeira: _Pagina, total: int
    ) -> None:
        """Confere a primeira página de uma lista da janela e baixa as demais, até a última ao alcance."""
        busca = self.busca
        self.soma_das_listas += total
        conferencia = ConferenciaDePaginas(
            busca.tribunal,
            n_pags=busca.paginas_ao_alcance(total),
            n_resultados=total,
            resultados_por_pagina=busca.por_pagina,
        )
        _conferir(busca, conferencia, 1, primeira)
        self.janelas[-1].append(primeira)
        paginas = range(2, busca.paginas_ao_alcance(total) + 1)
        for pagina in _barra(busca, janela, paginas):
            try:
                conteudo = self._pedir(buscar, pagina)
                _conferir(busca, conferencia, pagina, conteudo)
            except Exception:
                self._faltando = list(range(pagina, paginas.stop))
                raise
            self.janelas[-1].append(conteudo)


def _contar(busca: BuscaComTeto[_Pagina], primeira: _Pagina, onde: str) -> int:
    """O total que ``busca.contar_resultados`` lê na primeira página; levanta sem ele."""
    return _exigir_total(busca, busca.contar_resultados(primeira), onde)


def _exigir_total(busca: BuscaComTeto, total: int | None, onde: str) -> int:
    """``total``, lido na primeira página ``onde``; levanta quando ela não o traz."""
    if total is None:
        raise PaginaInesperadaError(
            f"{busca.tribunal}: a primeira página {onde} não traz a contagem de resultados; a busca não "
            "pode ser dividida nem baixada sem estimar.",
            tribunal=busca.tribunal,
            etapa="contagem",
            pagina=1,
        )
    return total


def _anunciar_divisao(busca: BuscaComTeto, total: int) -> None:
    """Avisa, na primeira divisão, o total da busca e as requisições da coleta que começa."""
    quantas, sem_total = ("pelo menos", _SEM_TOTAL) if busca.contagem_para_no_teto else ("cerca de", "")
    if busca.lista_acima_do_teto:
        teto = f"o portal só entrega os {busca.alcance} primeiros"
        sem_divisao = "Para baixar só até o teto, passe auto_chunk=False."
    else:
        teto = f"o portal não lista a busca com mais de {busca.alcance}"
        sem_divisao = "Para não dividir, restrinja a busca; com auto_chunk=False, a busca acima do teto levanta."
    avisar(
        f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e {teto}. Ela será dividida por "
        f"{busca.rotulo} e baixada inteira, em {quantas} {math.ceil(total / busca.por_pagina)} requisições."
        f"{sem_total} {sem_divisao}"
    )


def _conferir(busca: BuscaComTeto[_Pagina], conferencia: ConferenciaDePaginas, pagina: int, conteudo: _Pagina) -> None:
    """Confere uma página da janela pelos itens e pelas chaves deles."""
    conferencia.conferir_itens(pagina, busca.itens_da_pagina(conteudo))


def _conferir_datas(busca: BuscaComTeto[_Pagina], janela: IntervaloDeDatas, primeira: _Pagina) -> None:
    """Levanta se um item da primeira página de uma janela fechada tem data fora dela (``busca.data_do_item``)."""
    inicio, fim = janela
    if busca.data_do_item is None or inicio is None or fim is None:
        return
    for item in busca.itens(primeira) or ():
        if (data := busca.data_do_item(item)) is not None and not inicio <= data <= fim:
            raise RespostaInesperadaDaDivisaoError(
                f"{busca.tribunal}: a janela de {inicio} a {fim} trouxe um resultado de {data}. O portal não está "
                f"aplicando o filtro de {busca.rotulo} como esperado, e a coleta foi interrompida."
            )


def hoje() -> date:
    """A data de hoje no fuso da máquina, fim da janela quando a busca não tem data final.

    Fonte única da data de hoje da divisão: o raspador que fixa esse fim antes de
    dividir (o checkpoint do Falcao) também a lê aqui, e os testes a trocam num lugar só.
    """
    return datetime.now().astimezone().date()


def fechar_janela(janela: IntervaloDeDatas, piso: date) -> tuple[date, date]:
    """A janela com o limite aberto fechado em ``piso`` (início) e hoje (fim), como a divisão a parte.

    A divisão só parte a janela fechada cujo início vem antes do fim; a de
    um dia é baixada como está. O raspador que fixa o fim antes de dividir
    (o checkpoint do Falcao) fecha a janela por aqui, com a mesma regra.
    """
    fim = janela[1] or hoje()
    # Só o fim pedido, antes do piso: a janela começa nele, em vez de inverter.
    return janela[0] or min(piso, fim), fim


def partir_ao_meio(inicio: date, fim: date) -> tuple[tuple[date, date], tuple[date, date]]:
    """As duas metades de ``inicio`` a ``fim`` (inclusivos), contíguas e sem dia em comum; a mais antiga primeiro.

    A divisão daqui e a coleta integral do STF partem a janela por esta regra.

    Raises:
        ValueError: Se ``inicio`` não vem antes de ``fim``: o dia único não se parte, e quem chama
            decide antes o que fazer com ele.
    """
    if inicio >= fim:
        raise ValueError(f"Janela de {inicio} a {fim} não pode ser partida ao meio.")
    meio = inicio + (fim - inicio) // 2
    return (inicio, meio), (meio + timedelta(days=1), fim)


def _data(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _iso(valor: date | None) -> str | None:
    return valor.isoformat() if valor else None


def _janelas_filhas(busca: BuscaComTeto, janela: IntervaloDeDatas, total: int) -> list[IntervaloDeDatas]:
    """As janelas que substituem ``janela`` se ela passa do alcance, a mais antiga primeiro; vazio se ela é baixada.

    O limite aberto é fechado em ``busca.piso`` e hoje, e a janela é partida
    ao meio, sem dia em comum entre as metades. O dia único acima do alcance
    não tem filhas: avisa e é baixado.
    """
    if not busca.passa_do_alcance(total):
        return []
    inicio, fim = fechar_janela(janela, busca.piso)
    if inicio < fim:
        return list(partir_ao_meio(inicio, fim))
    if None in janela:
        return [(inicio, fim)]
    if busca.lista_acima_do_teto:
        teto, perda = f"só entrega os {busca.alcance} primeiros de uma busca", "os demais desse dia não foram baixados"
    else:
        teto, perda = f"não lista a busca com mais de {busca.alcance}", "nenhum desses resultados foi baixado"
    avisar(
        f"{busca.tribunal}: o dia {inicio} tem {busca.descrever(total)} resultados, e o portal {teto}; {perda}. "
        "Restrinja a busca por outro filtro para alcançá-los."
    )
    return []


def _barra(busca: BuscaComTeto, janela: IntervaloDeDatas, paginas: range) -> tqdm:
    """Barra de progresso sobre as ``paginas`` da janela: da segunda à última que o portal entrega."""
    legenda = "" if janela[0] is None or janela[1] is None else f" ({janela[0]} a {janela[1]})"
    return tqdm(paginas, desc=f"Baixando páginas {busca.tribunal}{legenda}")


def _sem_repetidos(busca: BuscaComTeto[_Pagina], janelas: list[list[_Pagina]]) -> list[_Pagina]:
    """As páginas de todas as janelas, em ordem, sem o item cuja chave já veio numa janela anterior.

    O item é retirado no lugar, da lista que ``busca.itens`` devolve. Com uma janela só, nada muda.
    """
    vistas: set[Hashable] = set()
    todas: list[_Pagina] = []
    for paginas in janelas:
        # Toda página baixada passou por ``_conferir``: a lista existe.
        listas = [itens for pagina in paginas if (itens := busca.itens(pagina)) is not None]
        for lista in listas:
            lista[:] = [item for item in lista if busca.chave(item) not in vistas]
        # Sem identificador (``None`` ou vazio) não há como saber se repete: o item fica, como na conferência.
        vistas.update(chave for lista in listas for item in lista if (chave := busca.chave(item)) not in (None, ""))
        todas.extend(paginas)
    return todas
