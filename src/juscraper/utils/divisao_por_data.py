"""Divisão de uma busca em janelas de data quando o portal corta os resultados num teto.

Para o portal que limita a quantidade de resultados: as janelas saem da
contagem que ele informa. O portal que limita o tamanho do intervalo de datas
(eSAJ, 1 ano) usa janelas fixas, em :func:`juscraper.utils.params.run_chunked_search`.

O raspador declara a busca uma vez (:class:`~juscraper.utils.busca_com_teto.BuscaComTeto`,
também importável daqui, com :func:`leitores_json` no portal JSON) e chama :func:`baixar_com_teto`, que
escolhe entre a divisão e o laço de páginas comum com os mesmos ganchos,
inclusive no portal cuja busca responde com um índice de listas (``listas_da_janela``).
"""
from __future__ import annotations

import contextlib
import copy
import dataclasses
import functools
from collections.abc import Callable, Hashable, Iterator
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Generic, TypedDict, TypeVar

from tqdm import tqdm

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.failures import descrever_erro
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.avisos_da_divisao import anunciar_divisao, aviso_dos_dias_cortados
from juscraper.utils.busca_com_teto import BuscaComTeto, ListaDoIndice, ListaEmCurso, nome_da_lista
from juscraper.utils.janelas_de_data import partir_em
from juscraper.utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    Paginas,
    RespostaJson,
    baixar_paginas_pedidas,
    levantar_coleta_parcial,
    menor_pagina,
    mensagem_de_coleta_parcial,
    pagina_pedida,
    recusar_alem_do_teto,
)
from juscraper.utils.pagination.chaves import chave_da_janela, chaves_canonicas, chaves_das_listas
from juscraper.utils.pagination.laco import coleta_completa
from juscraper.utils.params import IntervaloDeDatas

if TYPE_CHECKING:
    from juscraper.utils.pagination.retomada import Retomada

_Pagina = TypeVar("_Pagina")


class RespostaInesperadaDaDivisaoError(RuntimeError):
    """As contagens das janelas não condizem com a da busca: o portal ignora ou mudou o filtro de data.

    Sem esta trava, a divisão desceria até cada dia do intervalo, baixando o teto inteiro em todos.
    """


class LeitoresJson(TypedDict):
    """Os leitores de :class:`BuscaComTeto` no portal JSON: ``BuscaComTeto(**leitores_json(_RESPOSTA), ...)``."""

    contar_resultados: Callable[[object], int | None]
    itens: Callable[[object], list | None]
    chave: Callable[[dict], Hashable]


def leitores_json(resposta: RespostaJson) -> LeitoresJson:
    """``contar_resultados``, ``itens`` e ``chave`` lidos nos caminhos de ``resposta``, os mesmos do laço comum."""
    return LeitoresJson(contar_resultados=resposta.n_resultados, itens=resposta.lista, chave=resposta.chave_de)


def baixar_com_teto(  # noqa: PLR0913 - ponto de entrada comum; primeira é a página que o raspador já abriu
    busca: BuscaComTeto[_Pagina],
    paginas: Paginas | None,
    inicio: str | None,
    fim: str | None,
    *,
    auto_chunk: bool,
    primeira: _Pagina | None = None,
    retomada: Retomada | None = None,
) -> list[_Pagina]:
    """Baixa a busca dividindo-a por data (:func:`baixar_dividindo_por_data`) ou pelo laço de páginas comum.

    É o ponto de entrada de todo portal com teto que declara a
    :class:`BuscaComTeto`: a escolha entre a divisão e o laço comum fica
    aqui, e não no raspador. Com ``paginas=None`` e ``auto_chunk``, a página 1
    da busca decide: só a busca que passa do alcance vai à divisão; a que
    cabe nele vai ao laço comum, com os mesmos pedidos que com
    ``auto_chunk=False``. Senão, as ``paginas`` saem de
    :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`, com os ganchos
    da ``busca``: a contagem e a conferência pelos ``itens`` e ``chave``, o
    teto (a página pedida além dele levanta ``ValueError``; com
    ``paginas=None``, o download para nele com ``UserWarning``) e
    ``busca.parse`` na coleta parcial. Com a contagem que para no teto
    (``busca.teto_da_contagem`` igual a ``busca.teto``), a contagem no teto
    não diz se a busca passa dele: com ``paginas=None``, o aviso sai quando
    ela chega ao teto
    (:meth:`BuscaComTeto.avisar_contagem_no_teto`). Sem
    ``busca.lista_acima_do_teto``, não há teto de páginas: o portal lista a
    busca inteira ou nada.

    Com ``busca.listas_da_janela``, a primeira página da busca é o índice, e
    é sempre pedida. No laço comum, ``listas_da_janela`` lê o índice antes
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
        retomada: A pasta da coleta retomável, repassada ao caminho escolhido;
            com ela, o retorno é vazio e as tabelas ficam na pasta. Com
            ``busca.listas_da_janela``, no laço comum, cada lista grava na sua
            parte da pasta (:meth:`~juscraper.utils.pagination.Retomada.parte`),
            com os seus totais: a lista completa não é pedida, nem a página 1
            dela, e a falha numa lista, com página gravada, levanta
            ``ColetaParcialError`` com a pasta inteira. Com ``paginas=None`` e
            ``auto_chunk``, ou com índice, a escolha entre a divisão e o laço
            comum fica a da primeira sessão
            (:meth:`~juscraper.utils.pagination.Retomada.manter_divisao`); a
            pasta da busca que cabia no teto, gravada pela divisão antes de a
            página 1 decidir, segue pela divisão.

    Returns:
        As páginas baixadas, na ordem de :func:`baixar_dividindo_por_data` ou na ordem pedida.
    """
    buscar = functools.partial(busca.buscar, inicio, fim)
    # A pasta dividida segue dividida sem pedir a página 1, que só decidiria o que a pasta já decidiu.
    if retomada is not None and retomada.caminho == "divisao":
        return baixar_dividindo_por_data(busca, inicio, fim, primeira=primeira, retomada=retomada)
    # Um intervalo para todos os pedidos do laço comum: a página 1, o índice, a página 1 de cada lista e as demais.
    intervalo = IntervaloEntrePedidos()
    if primeira is not None:  # a de quem abriu a busca, que acabou de chegar
        intervalo.marcar_pedido()
    if busca.listas_da_janela is None and not (paginas is None and auto_chunk):
        return _LacoComum(busca, paginas, intervalo, retomada=retomada).baixar_lista(buscar, primeira)
    # A página 1 decide: só a busca que passa do alcance vai à divisão; a que cabe, ao laço comum, com os mesmos
    # pedidos e a mesma pasta de retomada que sem auto_chunk.
    if primeira is None:
        with intervalo.pedido(busca.sleep_time):
            primeira = buscar(1)
    total = busca.contar_resultados(primeira)
    dividir = paginas is None and auto_chunk and total is not None and busca.passa_do_alcance(total)
    if dividir if retomada is None else retomada.manter_divisao(dividir=dividir):
        return baixar_dividindo_por_data(busca, inicio, fim, primeira=primeira, retomada=retomada)
    if busca.listas_da_janela is None:  # a contagem ausente levanta no laço, como sem auto_chunk
        return _LacoComum(busca, paginas, intervalo, retomada=retomada).baixar_lista(buscar, primeira)
    listas = busca.listas_da_janela(primeira)  # antes da contagem: o gancho levanta na página que não é índice
    total_do_indice = _exigir_total(busca, total, "da busca")
    laco = _LacoComum(busca, paginas, intervalo, total_do_indice=total_do_indice, retomada=retomada)
    return laco.baixar_lista(buscar, primeira) if listas is None else laco.baixar_listas(listas)


class _LacoComum(Generic[_Pagina]):
    """O laço comum de :func:`baixar_com_teto`: a busca, ou cada lista do índice, com as ``paginas`` pedidas."""

    def __init__(
        self,
        busca: BuscaComTeto[_Pagina],
        paginas: Paginas | None,
        intervalo: IntervaloEntrePedidos,
        total_do_indice: int | None = None,
        retomada: Retomada | None = None,
    ) -> None:
        self.busca = busca
        self.paginas = paginas
        self.intervalo = intervalo  # o mesmo nas cópias de ``_na_parte``
        self.retomada = retomada
        # Sem lista acima do teto, o portal lista a busca inteira ou nada: não há teto de páginas.
        self.teto = busca.ultima_pagina if busca.lista_acima_do_teto else None
        if self.teto is not None:
            recusar_alem_do_teto(paginas, self.teto, tribunal=busca.tribunal)
        # O total que o índice informou, que decide o teto; ``None`` sem índice, e a lista informa o seu.
        self.total_do_indice = total_do_indice
        # O aviso da contagem no teto sai uma vez por busca, e não uma vez por lista do índice: a lista é
        # compartilhada com as cópias de ``_na_parte`` (uma por lista, com ``retomada``).
        self._avisou_do_teto = [False]

    def _contagem(self, pagina: _Pagina) -> Contagem[int]:
        lida = self.busca.contagem(pagina)
        total = lida.n_resultados if self.total_do_indice is None else self.total_do_indice
        if not self._avisou_do_teto[0]:
            self._avisou_do_teto[0] = self.busca.avisar_contagem_no_teto(self.paginas, total, lida.n_pags)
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
        das demais como fora do intervalo; com ``retomada``, ela vai para a
        pasta pelo laço comum.
        """
        busca, baixadas, retomada = self.busca, anteriores or [], self.retomada
        contagem: Contagem[int] | Callable[[_Pagina], Contagem[int]] = self._contagem
        if primeira is not None:
            contagem = lida or self._contagem(primeira)
            if contagem.n_resultados == 0 and retomada is None:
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
            retomada=retomada,
            intervalo=self.intervalo,
        )

    def baixar_listas(self, listas: list[Callable[[int], _Pagina]]) -> list[_Pagina]:
        """Baixa cada lista do índice, uma depois da outra; o índice sem lista não pede nada.

        Com ``retomada``, cada lista vai para a sua parte da pasta (:func:`_chaves_na_pasta`).
        """
        if not listas:
            self._avisar_sem_lista()
            return []
        nomes = [nome_da_lista(lista, posicao, len(listas)) for posicao, lista in enumerate(listas)]
        lacos = [self._na_parte(chave) for chave in _chaves_na_pasta(listas)]
        baixadas: list[_Pagina] = []
        varias = len(listas) > 1
        for posicao, lista in enumerate(listas):
            seguintes = nomes[posicao + 1:]
            baixadas.extend(lacos[posicao].baixar_do_indice(lista, nomes[posicao], seguintes, baixadas, varias=varias))
        return baixadas

    def _na_parte(self, chave: str) -> _LacoComum[_Pagina]:
        """Este laço, com a ``retomada`` na parte ``chave`` da pasta; sem ``retomada``, ele mesmo."""
        if self.retomada is None:
            return self
        laco = copy.copy(self)
        laco.retomada = self.retomada.parte(chave)
        return laco

    def _avisar_sem_lista(self) -> None:
        """Avisa quando o índice sem lista a pedir está no teto: as listas podem ter sido cortadas nele."""
        busca, total = self.busca, self.total_do_indice or 0
        if busca.passa_do_alcance(total):
            avisar(
                f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e o portal só entrega os "
                f"{busca.alcance} primeiros; nenhum deles está nas listas pedidas, e o resultado sai vazio. Com "
                f"paginas=None e auto_chunk=True, a busca é dividida por {busca.rotulo} e baixada inteira."
            )

    def baixar_do_indice(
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
        lista entre várias não sugere pedir de novo só as que faltam. Com
        ``retomada`` (a parte da pasta da lista), a lista que os totais
        gravados dão como completa não é pedida, e a falha com página gravada
        levanta a coleta parcial da pasta.
        """
        busca = self.busca
        if self.retomada is not None and coleta_completa(
            self.retomada, self.paginas, self.teto, tribunal=busca.tribunal
        ):
            return []

        mensagem = ListaEmCurso(busca.tribunal, nome, seguintes).mensagem

        def parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
            return mensagem(faltando[0], faltando, len(anteriores) + n_baixadas, exc)

        pagina = 1
        try:
            with self.intervalo.pedido(busca.sleep_time):
                primeira = lista(1)
            lida = self._contagem(primeira)
            # Sem página desta lista baixada, a que falha é a primeira requisição do laço, a menor pedida.
            pagina = menor_pagina(self.paginas)
            # Com uma lista só, o texto padrão, que sugere pedir de novo as páginas que faltam.
            return self.baixar_lista(lista, primeira, anteriores, parcial if varias else None, lida)
        except ColetaParcialError:
            raise
        except Exception as exc:  # vai para ColetaParcialError se uma lista anterior já trouxe páginas
            if pagina != 1 or not isinstance(exc, busca.recusas):
                texto = functools.partial(mensagem, pagina, None, len(anteriores), exc)
                self._levantar_parcial(exc, nome, anteriores, texto)
            raise

    def _levantar_parcial(
        self, exc: Exception, nome: str, anteriores: list[_Pagina], mensagem: Callable[[], str]
    ) -> None:
        """Levanta o ``ColetaParcialError`` da falha numa lista, se há o que guardar; senão volta, e quem relança.

        Com ``retomada``, a coleta parcial da pasta inteira; sem ela, a das
        listas anteriores, com a ``mensagem`` da lista.
        """
        busca = self.busca
        if self.retomada is not None:
            self.retomada.levantar_parcial(exc, lambda: busca.parse([]), f"Parou na lista {nome}.")
        else:
            levantar_coleta_parcial(busca.parse, anteriores, exc, mensagem)


def _chaves_na_pasta(listas: list[Callable[[int], Any]]) -> list[str]:
    """As chaves das listas do índice na pasta da retomada: o nome da :class:`ListaDoIndice` ou a posição.

    O nome, e não a posição, para que a lista nova que o portal ofereça numa
    retomada não tome a pasta de outra.
    """
    return chaves_das_listas([
        lista.nome if isinstance(lista, ListaDoIndice) else str(posicao + 1) for posicao, lista in enumerate(listas)
    ])


def baixar_dividindo_por_data(
    busca: BuscaComTeto[_Pagina],
    inicio: str | None,
    fim: str | None,
    *,
    primeira: _Pagina | None = None,
    retomada: Retomada | None = None,
) -> list[_Pagina]:
    """Baixa todas as páginas de uma busca, dividindo-a por data quando ela passa do teto do portal.

    Para o portal que só entrega os ``busca.teto`` primeiros resultados e
    informa o total inteiro em toda página (10.000 no TJBA e no TJRO), ou
    cuja contagem para em ``busca.teto_da_contagem``: no teto (ComunicaCNJ,
    TJPA e TJPE) ou acima dele (Falcão: entrega 200 e conta até 10000). A
    primeira página da busca, pedida com ``inicio`` e ``fim`` como vieram
    (``AAAA-MM-DD`` ou ``None``), diz o total; ``primeira`` é essa página,
    quando quem chama já a baixou. Se ele cabe no teto, as demais
    páginas saem como numa busca comum. Se não cabe, a janela de data é
    cortada e cada parte passa pelo mesmo teste, até caber; a divisão segue a
    contagem que o portal informa, não um tamanho fixo de janela. Com o total
    real, a janela é cortada de uma vez em ``busca.partes_do_corte(total)``
    partes de mesmo tamanho em dias, e a página 1 de cada parte serve para
    contá-la e, se ela cabe, para baixá-la. Com a contagem parada
    (``busca.contagem_parou``), o total real é desconhecido, e a janela é
    partida ao meio. Com ``busca.corte_proporcional=False``, toda janela é
    partida ao meio, como antes do corte proporcional: é a regra do
    checkpoint que o Falcao dividiu antes dele.

    * A primeira divisão emite ``UserWarning`` com o total e o número
      aproximado de requisições da coleta que começa, a
      ``busca.nota_da_divisao`` e a dica de ``retomada``, que todo método
      que divide aceita.
    * Ao dividir, o limite aberto vira ``busca.piso`` (início) ou a data de
      hoje (fim), sem novo pedido. O registro sem a data do filtro, ou fora desse intervalo,
      não entra em janela nenhuma: se as janelas somam menos que o total da
      busca original, um ``UserWarning`` ao fim diz os dois números.
    * As janelas saem da mais recente para a mais antiga. Cada uma traz os
      resultados na ordem do portal, mas a ordem entre janelas é a de data.
    * O dia que sozinho passa do teto não se divide: saem os primeiros
      resultados dele, até o teto (nenhum, sem ``busca.lista_acima_do_teto``).
      Quando ``por_pagina`` não divide o teto, vale a última página inteira
      dentro dele (``busca.alcance``). Um ``UserWarning`` só, ao fim da
      coleta (também da parcial, antes do erro), dá o número desses dias, a
      contagem de cada um (até 10 dias, e "e mais N") e quantos resultados
      ficaram de fora.
    * Cada página baixada é conferida
      (:class:`~juscraper.utils.pagination.ConferenciaDePaginas`): a que não é
      de resultados (``busca.itens`` devolve ``None``), a que vem sem item
      dentro do total da janela e a que repete outra da mesma janela levantam.
    * Com divisão, o item que já veio numa janela anterior (``busca.chave``
      igual) é retirado da página em que reaparece. A repetição dentro de uma
      mesma janela é do portal e fica como veio. O portal segue indexando
      durante a coleta: a soma das janelas pode passar do total que a
      primeira página informou.
    * Com ``retomada``, o fim da busca sem data final é fixado na primeira
      sessão (:meth:`~juscraper.utils.pagination.Retomada.fixar_fim`), para a
      retomada em outro dia refazer as mesmas janelas; o total de cada janela
      visitada vai para a pasta, e a retomada parte as janelas por ele, sem
      requisitá-las de novo. A regra de corte também fica a da primeira
      sessão (:attr:`~juscraper.utils.pagination.Retomada.corte_proporcional`).
      Cada página conferida vai para a pasta como
      ``busca.parse`` dela, já sem os itens repetidos de janelas anteriores,
      e a página gravada não é pedida de novo. O aviso da primeira divisão
      sai só na sessão que a decide. O retorno é vazio, e a falha com página
      gravada, desta sessão ou de outra, levanta ``ColetaParcialError`` com
      todas elas. Com ``busca.listas_da_janela``, as listas que o índice da
      janela ofereceu vão para a pasta com a janela, e cada lista, com o seu
      total e as suas páginas: a janela cujas listas estão todas completas não
      é pedida de novo, nem o índice dela, e a lista completa também não.

    Raises:
        ColetaParcialError: Quando uma requisição falha depois de alguma
            página baixada, com divisão ou não, como no laço comum. A coleta
            para ali; ``resultado`` traz ``busca.parse`` das baixadas, e a
            mensagem, o intervalo de datas que falta ou, sem divisão, as
            páginas para ``paginas=``.
        RespostaInesperadaDaDivisaoError: Como causa do ``ColetaParcialError``,
            quando as janelas somam mais que o dobro do total da busca (salvo
            quando a contagem da busca parou, ``busca.contagem_parou``), ou quando, com
            ``busca.data_do_item``, a primeira página de uma janela traz um
            resultado de fora dela.
        PaginaInesperadaError: Quando a primeira página de uma janela não traz
            a contagem, ou nos casos de ``ConferenciaDePaginas.conferir``;
            depois de outra página baixada, como causa do
            ``ColetaParcialError``.
        Exception: A falha de ``busca.buscar``, como veio, quando ainda não há
            página baixada.
    """
    if retomada is not None:
        _baixar_na_pasta(busca, inicio, fim, retomada, primeira)
        return []
    coleta = _Coleta(busca, primeira)
    pendentes: list[IntervaloDeDatas] = [(_data(inicio), _data(fim))]
    with coleta.avisando_dias_cortados():
        while pendentes:
            janela = pendentes.pop()
            try:
                pendentes.extend(coleta.visitar(janela))
            except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
                if coleta.dividiu:  # sem divisão, a falha numa lista já levantou em _Coleta._baixar_janela
                    coleta.levantar_parcial(janela, (pendentes[0] if pendentes else janela)[0], exc)
                raise
    _avisar_diferenca(coleta)
    return _sem_repetidos(busca, coleta.janelas)


def _avisar_diferenca(coleta: _Coleta) -> None:
    """Avisa quando as janelas somam menos que o total da busca: a diferença não foi baixada."""
    busca = coleta.busca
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


def _baixar_na_pasta(
    busca: BuscaComTeto[_Pagina], inicio: str | None, fim: str | None, retomada: Retomada, primeira: _Pagina | None
) -> None:
    """A divisão com ``retomada``: as janelas e as páginas vão para a pasta, e a retomada pula o que já está lá.

    A busca vai ao portal como pedida, também sem data final; o fim fixado
    na pasta só fecha a janela aberta que se parte.
    """
    fim_fixado = retomada.fixar_fim(fim or hoje().isoformat())
    # A regra de corte da sessão que fixou o fim (Retomada.corte_proporcional): a retomada refaz as mesmas janelas.
    busca = dataclasses.replace(busca, corte_proporcional=busca.corte_proporcional and retomada.corte_proporcional)
    coleta = _ColetaNaPasta(busca, retomada, _data(fim_fixado), primeira)
    pendentes: list[IntervaloDeDatas] = [(_data(inicio), _data(fim))]
    with coleta.avisando_dias_cortados():
        while pendentes:
            janela = pendentes.pop()
            try:
                pendentes.extend(coleta.visitar(janela))
            except Exception as exc:
                retomada.levantar_parcial(
                    exc, lambda: busca.parse([]), f"Parou na janela de {busca.rotulo} de {janela[0]} a {janela[1]}."
                )
                raise
    _avisar_diferenca(coleta)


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
        self.fim: date | None = None  # o fim que fecha a janela aberta ao parti-la; None é hoje
        # Os dias que sozinhos passam do alcance, com a contagem de cada um, para o aviso do fim da coleta.
        self.dias_cortados: list[tuple[date, int]] = []
        self._entre_paginas = IntervaloEntrePedidos()
        self._primeira = primeira

    @property
    def dividiu(self) -> bool:
        """Se a busca já passou do alcance do portal e foi dividida."""
        return self.total_da_busca > 0

    def levantar_parcial(self, janela: IntervaloDeDatas, mais_antiga: date | None, exc: Exception) -> None:
        """O ``ColetaParcialError`` da falha ``exc`` na ``janela`` da coleta dividida (``levantar_coleta_parcial``).

        A mensagem diz o intervalo que falta, de ``mais_antiga`` ao fim da ``janela``.
        """
        busca = self.busca

        def mensagem() -> str:
            return (
                f"{busca.tribunal}: a coleta dividida por {busca.rotulo} parou na janela de {janela[0]} a "
                f"{janela[1]}: {descrever_erro(exc)}. O atributo .resultado do erro traz o que foi baixado, "
                f"inclusive as páginas já lidas dessa janela. Falta o intervalo de {mais_antiga} a {janela[1]}: "
                f"repita a busca com {busca.rotulo}_inicio e {busca.rotulo}_fim nessas datas e junte os "
                "resultados, retirando as linhas repetidas."
            )

        falhas = [(str(janela[0]), str(janela[1]), exc)]
        levantar_coleta_parcial(busca.parse, _sem_repetidos(busca, self.janelas), exc, mensagem, falhas=falhas)

    def _pedir(self, buscar: Callable[[int], _Pagina], pagina: int) -> _Pagina:
        with self._entre_paginas.pedido(self.busca.sleep_time):
            return buscar(pagina)

    def _buscar_na(self, janela: IntervaloDeDatas) -> Callable[[int], _Pagina]:
        """``busca.buscar`` restrita à janela: pede a página (1-based) dela."""
        return lambda pagina: self.busca.buscar(_iso(janela[0]), _iso(janela[1]), pagina)

    def visitar(self, janela: IntervaloDeDatas) -> list[IntervaloDeDatas]:
        """Pede a primeira página da janela e a baixa inteira, ou devolve as janelas que a substituem.

        Com o total da janela já conhecido (:meth:`_total_conhecido`, a
        retomada), a primeira página não é pedida para contar.
        """
        busca = self.busca
        buscar = self._buscar_na(janela)
        guardada, self._primeira = self._primeira, None
        total, primeira = self._total_conhecido(janela), guardada
        contou = total is None
        if total is None:
            # A página já baixada, a da busca original, conta como o primeiro pedido do intervalo.
            primeira = self._pedir(buscar if guardada is None else lambda _: guardada, 1)
            total = _contar(busca, primeira, f"da janela de {janela[0]} a {janela[1]}")
            if self.dividiu:  # a busca de quem chamou não é conferida: só as janelas que a divisão criou
                _conferir_datas(busca, janela, primeira)
        filhas = self._janelas_filhas(janela, total)
        if filhas and not self.dividiu:
            self.total_da_busca = total
            if contou and busca.anunciar_divisao:  # só a sessão que decide a divisão avisa
                anunciar_divisao(busca, total)
        elif not filhas and busca.passa_do_alcance(total):  # o dia único acima do alcance
            self.dias_cortados.append((fechar_janela(janela, busca.piso)[0], total))
        self._registrar_total(janela, total)
        if self._baixada(janela, total):
            self._somar(total)
            self._baixar_janela(janela, buscar, primeira, total)
        return filhas

    def _baixada(self, janela: IntervaloDeDatas, total: int) -> bool:
        """Se a janela de ``total`` resultados é baixada, e não partida (:meth:`_janelas_filhas`) nem pulada.

        A janela vazia de uma busca dividida não tem o que devolver; a busca
        vazia devolve a sua página. O dia acima do teto, no portal que não o
        lista, não tem o que baixar.
        """
        busca = self.busca
        sem_lista = busca.passa_do_alcance(total) and not busca.lista_acima_do_teto
        return not (self._janelas_filhas(janela, total) or sem_lista or (not total and self.dividiu))

    def _janelas_filhas(self, janela: IntervaloDeDatas, total: int) -> list[IntervaloDeDatas]:
        """As janelas que substituem ``janela`` se ela passa do alcance, a mais antiga primeiro; vazio se é baixada.

        O limite aberto é fechado em ``self.fim`` (o fixado na retomada) ou
        hoje, e em ``busca.piso``. Com o total real e
        ``busca.corte_proporcional``, a janela é cortada de uma vez em
        ``busca.partes_do_corte(total)`` partes; com a contagem parada, ou sem o
        corte proporcional, em duas (:func:`partir_em`). As filhas não têm dia
        em comum. O dia único acima do alcance
        não tem filhas: é baixado até o alcance (nada, sem
        ``busca.lista_acima_do_teto``) e vai para o aviso do fim da coleta
        (:meth:`avisando_dias_cortados`).
        """
        busca = self.busca
        if not busca.passa_do_alcance(total):
            return []
        janela = (janela[0], janela[1] or self.fim)
        inicio, fim = fechar_janela(janela, busca.piso)
        if inicio < fim:
            proporcional = busca.corte_proporcional and not busca.contagem_parou(total)
            return list(partir_em(inicio, fim, busca.partes_do_corte(total) if proporcional else 2))
        return [(inicio, fim)] if None in janela else []

    @contextlib.contextmanager
    def avisando_dias_cortados(self) -> Iterator[None]:
        """Ao sair, um ``UserWarning`` só com os dias que passam do alcance (``aviso_dos_dias_cortados``).

        O aviso sai também quando a coleta para, por erro ou interrupção, antes
        de o erro subir; com os avisos virando erro (``-W error``), ele não
        toma o lugar do erro, que traz o resultado parcial.
        """
        try:
            yield
        except BaseException:
            with contextlib.suppress(Warning):
                self._avisar_dias_cortados()
            raise
        self._avisar_dias_cortados()

    def _avisar_dias_cortados(self) -> None:
        if self.dias_cortados:
            avisar(aviso_dos_dias_cortados(self.busca, sorted(self.dias_cortados)))

    def _somar(self, total: int) -> None:
        """Soma o total da janela baixada; levanta se as janelas passam do dobro da busca dividida."""
        busca = self.busca
        self.soma_das_janelas += total
        if (
            self.dividiu
            and not busca.contagem_parou(self.total_da_busca)
            and self.soma_das_janelas > 2 * self.total_da_busca
        ):
            raise RespostaInesperadaDaDivisaoError(
                f"{busca.tribunal}: as janelas de {busca.rotulo} já somam {self.soma_das_janelas} resultados, "
                f"mais que o dobro dos {self.total_da_busca} da busca. O portal não está aplicando o filtro "
                "de data como esperado, e a coleta foi interrompida."
            )

    def _total_conhecido(self, janela: IntervaloDeDatas) -> int | None:  # noqa: ARG002 - gancho da retomada
        """O total da janela sem requisição; aqui, nenhum (a retomada lê o gravado)."""
        return None

    def _registrar_total(self, janela: IntervaloDeDatas, total: int) -> None:
        """Guarda o total da janela visitada; aqui, nada (a retomada o grava na pasta)."""

    def _baixar_janela(
        self, janela: IntervaloDeDatas, buscar: Callable[[int], _Pagina], primeira: _Pagina | None, total: int
    ) -> None:
        """Baixa a janela que cabe no teto: a lista dela, ou cada lista do índice (``busca.listas_da_janela``).

        O índice sem lista a pedir (``[]``) não pede nada, nem espera o intervalo.
        """
        if primeira is None:  # só com o total conhecido, que esta coleta não tem
            primeira = self._pedir(buscar, 1)
        self.janelas.append([])
        listas = self.busca.listas_da_janela(primeira) if self.busca.listas_da_janela else None
        if listas is None:
            self._visitar_lista(janela, buscar, [], primeira, total)
            return
        # Os nomes só na lista entre várias, como no laço comum: a lista única tem o texto dele.
        nomes = [nome_da_lista(lista, n, len(listas)) for n, lista in enumerate(listas)] if len(listas) > 1 else []
        for posicao, buscar_lista in enumerate(listas):
            self._visitar_lista(janela, buscar_lista, nomes[posicao:])

    def _visitar_lista(
        self,
        janela: IntervaloDeDatas,
        buscar: Callable[[int], _Pagina],
        nomes: list[str],
        primeira: _Pagina | None = None,
        total: int = 0,
    ) -> None:
        """Baixa uma lista da janela; sem ``primeira``, uma do índice, cuja página 1 dá o total.

        Sem divisão, a falha nela levanta como no laço comum (:meth:`_levantar_sem_divisao`).
        """
        antes = len(self.janelas[-1])
        try:
            if primeira is None:
                primeira = self._pedir(buscar, 1)
                if self.dividiu:  # o índice não traz itens: a data é conferida na lista
                    _conferir_datas(self.busca, janela, primeira)
                total = _contar(self.busca, primeira, f"de uma lista da janela de {janela[0]} a {janela[1]}")
            self._baixar_lista(janela, buscar, primeira, total)
        except Exception as exc:
            if not self.dividiu:
                self._levantar_sem_divisao(exc, nomes, len(self.janelas[-1]) - antes, total)
            raise

    def _levantar_sem_divisao(self, exc: Exception, nomes: list[str], n_da_lista: int, total: int) -> None:
        """O ``ColetaParcialError`` da falha numa lista sem divisão (o dia único acima do alcance), como no laço comum.

        ``nomes``: o da lista que falhou e os das seguintes (vazio na lista única); ``n_da_lista`` e ``total``: as
        páginas baixadas dela e o total dela. Sem nenhuma, a recusa (``busca.recusas``) volta, e quem chama a relança.
        """
        busca = self.busca
        if not n_da_lista and isinstance(exc, busca.recusas):
            return
        faltando = list(range(n_da_lista + 1, busca.paginas_ao_alcance(total) + 1)) or [n_da_lista + 1]
        baixadas = _sem_repetidos(busca, self.janelas)
        if nomes:
            texto = functools.partial(
                ListaEmCurso(busca.tribunal, nomes[0], nomes[1:]).mensagem,
                faltando[0], faltando if n_da_lista else None, len(baixadas), exc,
            )
        else:
            texto = functools.partial(mensagem_de_coleta_parcial, busca.tribunal, faltando, len(baixadas), exc)
        levantar_coleta_parcial(busca.parse, baixadas, exc, texto)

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
        for pagina in _barra(busca, janela, total):
            conteudo = self._pedir(buscar, pagina)
            _conferir(busca, conferencia, pagina, conteudo)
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


class _ColetaNaPasta(_Coleta[_Pagina]):
    """A coleta dividida com ``retomada``: grava cada página lida e pula as janelas e páginas já gravadas.

    A janela visitada numa sessão anterior e partida, ou baixada inteira, segue
    pelo total gravado, sem requisição. A incompleta é contada de novo
    (:meth:`_total_conhecido`): com o mesmo total, continua de onde parou; com
    outro, as páginas gravadas dela saem (:meth:`_registrar_total`), e ela
    recomeça, partida se agora passa do alcance. Os itens repetidos de janelas
    anteriores saem de cada página antes de ela ser gravada, como em
    :func:`_sem_repetidos`, pelas chaves das páginas gravadas e das novas, na
    ordem em que as janelas são visitadas.
    """

    def __init__(
        self,
        busca: BuscaComTeto[_Pagina],
        retomada: Retomada,
        fim: date | None,
        primeira: _Pagina | None = None,
    ) -> None:
        super().__init__(busca, primeira)
        self.retomada = retomada
        self.fim = fim  # o fixado na primeira sessão
        self._vistas: set[Hashable] = set()

    def _total_conhecido(self, janela: IntervaloDeDatas) -> int | None:
        """O total gravado da janela visitada numa sessão anterior; ``None`` (contar de novo) se ela está incompleta.

        A janela partida pelo total gravado não é contada de novo: as filhas
        têm os seus totais. A baixada inteira também não. A incompleta (falta
        página, ou lista do índice) é, e a página 1 que a conta serve também
        para baixá-la: sem ela, a página além do total encolhido voltaria
        vazia, e a conferência pararia toda retomada ali.
        """
        chave = _chave(janela)
        total = self.retomada.total_da_janela(chave)
        if total is None or not self._baixada(janela, total):
            return total
        nomes: list[str | None] | None = [None] if self.busca.listas_da_janela is None else self.retomada.listas(chave)
        return total if nomes is not None and self._completas(chave, nomes) is not None else None

    def _registrar_total(self, janela: IntervaloDeDatas, total: int) -> None:
        """Grava o total da janela; o total que mudou desde a sessão anterior tira da leitura as páginas dela.

        Saem as páginas da janela e as das listas do índice dela (:meth:`_trocar_total`): misturadas às de agora,
        repetiriam ou omitiriam itens.
        """
        chave = _chave(janela)
        listas = [f"{chave}/{nome}" for nome in self.retomada.listas(chave) or [] if nome is not None]
        self._trocar_total(chave, listas, f"da janela de {self.busca.rotulo} de {janela[0]} a {janela[1]}", total)

    def _trocar_total(self, chave: str, partes: list[str], onde: str, total: int) -> None:
        """Grava o ``total`` da janela ou lista ``chave``; se ele mudou desde a sessão anterior, ela recomeça.

        As unidades gravadas dela e das ``partes`` saem da leitura, e os totais
        das ``partes`` são esquecidos
        (:meth:`~juscraper.utils.pagination.Retomada.trocar_total`, sem apagar
        arquivos), com ``UserWarning`` quando havia alguma.
        """
        anterior, n_paginas = self.retomada.trocar_total(chave, total, partes)
        if n_paginas:
            avisar(
                f"{self.busca.tribunal}: o total {onde} mudou de {anterior} para {total} desde a sessão anterior. "
                f"As {n_paginas} página(s) dela gravadas em {self.retomada.pasta} saem do resultado, e ela é baixada "
                "de novo; as janelas completas foram mantidas. Para a busca de agora inteira, use outra pasta."
            )

    def _baixar_janela(
        self, janela: IntervaloDeDatas, buscar: Callable[[int], _Pagina], primeira: _Pagina | None, total: int
    ) -> None:
        """Confere e grava as páginas da janela que faltam na pasta, lista a lista no portal com índice.

        Os itens desta janela só entram nos vistos no fim dela: a retirada dos
        repetidos vale entre janelas, e não entre as listas de uma janela.
        """
        chave = _chave(janela)
        if self.busca.listas_da_janela is None:
            self._vistas.update(self._gravar_lista(janela, chave, buscar, primeira, total))
            return
        gravadas = self.retomada.listas(chave)
        completas = None if gravadas is None else self._completas(chave, gravadas)
        if completas is None:  # o índice ainda não foi lido, ou falta alguma lista: ele é pedido
            self._vistas.update(self._baixar_do_indice(janela, chave, buscar, primeira, total))
        else:
            self._vistas.update(*(self._somar_lista(*completa) for completa in completas))

    def _baixar_do_indice(
        self, janela: IntervaloDeDatas, chave: str, buscar: Callable[[int], _Pagina], primeira: _Pagina | None,
        total: int,
    ) -> set[Hashable]:
        """Lê o índice da janela, grava as listas dele e baixa as que faltam; devolve as chaves dos itens."""
        busca = self.busca
        if primeira is None:  # o total veio da pasta, e o índice não foi pedido nesta sessão
            primeira = self._pedir(buscar, 1)
        listas = busca.listas_da_janela(primeira) if busca.listas_da_janela else None
        if listas is None:  # a página da janela já é a lista
            self.retomada.registrar_listas(chave, [None])
            return self._gravar_lista(janela, chave, buscar, primeira, total)
        nomes = _chaves_na_pasta(listas)
        self.retomada.registrar_listas(chave, list(nomes))
        na_janela: set[Hashable] = set()
        for nome, lista in zip(nomes, listas, strict=True):
            parte = f"{chave}/{nome}"
            if (completa := self._completa(parte)) is not None:
                na_janela |= self._somar_lista(*completa)
                continue
            primeira_da_lista = self._pedir(lista, 1)
            if self.dividiu:  # o índice não traz itens: a data é conferida na lista
                _conferir_datas(busca, janela, primeira_da_lista)
            onde = f"da lista {nome} da janela de {janela[0]} a {janela[1]}"
            total_da_lista = _contar(busca, primeira_da_lista, onde)
            self._trocar_total(parte, [], onde, total_da_lista)
            na_janela |= self._gravar_lista(janela, parte, lista, primeira_da_lista, total_da_lista)
        return na_janela

    def _completa(self, parte: str) -> tuple[int, set[Hashable]] | None:
        """O total gravado da lista e as chaves dos itens dela, se todas as páginas estão na pasta; senão ``None``."""
        total = self.retomada.total_da_janela(parte)
        if total is None:
            return None
        gravadas = self.retomada.gravadas(parte)
        if any(pagina not in gravadas for pagina in range(1, self.busca.paginas_ao_alcance(total) + 1)):
            return None
        return total, {chave for gravada in gravadas.values() for chave in gravada.chaves} - {None, ""}

    def _completas(self, chave: str, nomes: list[str | None]) -> list[tuple[int, set[Hashable]]] | None:
        """O total e as chaves de cada lista gravada da janela, se todas estão completas na pasta; senão ``None``."""
        completas = [self._completa(chave if nome is None else f"{chave}/{nome}") for nome in nomes]
        return None if None in completas else [completa for completa in completas if completa is not None]

    def _somar_lista(self, total: int, chaves: set[Hashable]) -> set[Hashable]:
        """Soma o total da lista já completa na pasta, para o aviso final, e devolve as chaves dela."""
        self.soma_das_listas += total
        return chaves

    def _gravar_lista(
        self, janela: IntervaloDeDatas, parte: str, buscar: Callable[[int], _Pagina], primeira: _Pagina | None,
        total: int,
    ) -> set[Hashable]:
        """Confere e grava as páginas da lista (a janela, ou uma lista dela) que faltam; devolve as chaves lidas."""
        busca = self.busca
        self.soma_das_listas += total
        conferencia = ConferenciaDePaginas(
            busca.tribunal,
            n_pags=busca.paginas_ao_alcance(total),
            n_resultados=total,
            resultados_por_pagina=busca.por_pagina,
        )
        gravadas = self.retomada.gravadas(parte)
        na_lista: set[Hashable] = set()
        for pagina, gravada in gravadas.items():
            conferencia.registrar(pagina, gravada.chaves)
            na_lista.update(gravada.chaves)
        faltam = [pagina for pagina in range(1, busca.paginas_ao_alcance(total) + 1) if pagina not in gravadas]
        for pagina in tqdm(faltam, desc=_descricao_da_barra(busca, janela), disable=len(faltam) <= 1):
            conteudo = primeira if pagina == 1 and primeira is not None else self._pedir(buscar, pagina)
            na_lista.update(self._gravar_pagina(pagina, conteudo, conferencia, parte))
        return na_lista - {None, ""}

    def _gravar_pagina(
        self, pagina: int, conteudo: _Pagina, conferencia: ConferenciaDePaginas, chave: str
    ) -> list[Hashable]:
        """Confere a página, tira os itens de janelas anteriores, grava e devolve as chaves lidas."""
        busca = self.busca
        lidos = chaves_canonicas(busca.itens_da_pagina(conteudo))
        conferencia.conferir_itens(pagina, lidos)
        if (itens := busca.itens(conteudo)) is not None and lidos is not None and self._vistas:
            itens[:] = [item for item, lida in zip(itens, lidos[1], strict=True) if lida not in self._vistas]
        self.retomada.gravar(pagina, busca.parse([conteudo]), lidos, janela=chave)
        return [] if lidos is None else list(lidos[1])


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
    dividir (a pasta antiga do Falcao) também a lê aqui, e os testes a trocam num lugar só.
    """
    return datetime.now().astimezone().date()


def fechar_janela(janela: IntervaloDeDatas, piso: date) -> tuple[date, date]:
    """A janela com o limite aberto fechado em ``piso`` (início) e hoje (fim), como a divisão a parte.

    A divisão só parte a janela fechada cujo início vem antes do fim; a de
    um dia é baixada como está. O raspador que fixa o fim antes de dividir
    (a pasta antiga do Falcao) fecha a janela por aqui, com a mesma regra.
    """
    fim = janela[1] or hoje()
    # Só o fim pedido, antes do piso: a janela começa nele, em vez de inverter.
    return janela[0] or min(piso, fim), fim


def _data(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _iso(valor: date | None) -> str | None:
    return valor.isoformat() if valor else None


def _chave(janela: IntervaloDeDatas) -> str:
    """A janela como chave do índice e nome de pasta na retomada."""
    return chave_da_janela(_iso(janela[0]), _iso(janela[1]))


def _descricao_da_barra(busca: BuscaComTeto, janela: IntervaloDeDatas) -> str:
    legenda = "" if janela[0] is None or janela[1] is None else f" ({janela[0]} a {janela[1]})"
    return f"Baixando páginas {busca.tribunal}{legenda}"


def _barra(busca: BuscaComTeto, janela: IntervaloDeDatas, total: int) -> tqdm:
    """Barra de progresso sobre as páginas da janela a partir da segunda, até a última que o portal entrega."""
    return tqdm(range(2, busca.paginas_ao_alcance(total) + 1), desc=_descricao_da_barra(busca, janela))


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
