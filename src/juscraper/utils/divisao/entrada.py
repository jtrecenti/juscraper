"""A entrada de todo portal com teto: :func:`baixar_com_teto` escolhe entre a divisão por data e o laço comum.

O raspador declara a busca uma vez (:class:`~juscraper.utils.divisao.BuscaComTeto`)
e chama :func:`baixar_com_teto`, que a baixa dividida por data
(:func:`~juscraper.utils.divisao.baixar_dividindo_por_data`) ou pelo laço de páginas
comum com os mesmos ganchos, inclusive no portal cuja busca responde com um
índice de listas (``listas_da_janela``).
"""
from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Generic, TypeVar

from juscraper.common.avisos import avisar
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    Paginas,
    baixar_paginas_pedidas,
    coleta_completa,
    levantar_coleta_parcial,
    menor_pagina,
    pagina_pedida,
    recusar_alem_do_teto,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.repasse import Repasse

from .busca import BuscaComTeto, JanelaDaColeta, ListasDaJanela
from .coleta import baixar_dividindo_por_data, intervalo_com_primeira, pedir_com_pausa
from .listas import Lista, listas_do_indice

if TYPE_CHECKING:
    from juscraper.utils.pagination import Retomada

_Pagina = TypeVar("_Pagina")


@dataclass(frozen=True, kw_only=True)
class OpcoesDaColeta(Generic[_Pagina]):
    """O que :func:`baixar_com_teto` aceita além da busca, da seleção e do intervalo.

    Attributes:
        auto_chunk: Se a busca com ``paginas=None`` é dividida por data.
        primeira: Página 1 já baixada por quem abriu a busca (não é pedida de novo).
        retomada: Pasta da coleta retomável; com ela, o retorno é vazio e as tabelas ficam no banco da pasta. Se a
            pasta já iniciou divisão, segue dividida sem pedir a página 1; se já está completa no laço comum,
            volta sem requisição.
    """

    auto_chunk: bool
    primeira: _Pagina | None = None
    retomada: Retomada | None = None


def baixar_com_teto(
    busca: BuscaComTeto[_Pagina],
    paginas: Paginas | None,
    inicio: str | None,
    fim: str | None,
    opcoes: OpcoesDaColeta[_Pagina],
) -> list[_Pagina]:
    """Baixa a busca dividindo-a por data (:func:`baixar_dividindo_por_data`) ou pelo laço de páginas comum.

    É o ponto de entrada de todo portal com teto que declara a :class:`BuscaComTeto`: a escolha entre a divisão e o
    laço comum fica aqui, e não no raspador. Com ``paginas=None`` e ``auto_chunk``, a página 1 da busca decide: só a
    busca que passa do alcance vai à divisão; a que cabe nele vai ao laço comum, com os mesmos pedidos que com
    ``auto_chunk=False``, salvo a dividida em dias (``busca.por_dia``). Senão, as ``paginas`` saem de
    :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`,
    com os ganchos da ``busca``. Com a contagem que para no teto (``busca.teto_da_contagem`` igual a ``busca.teto``),
    a contagem no teto não diz se a busca passa dele: com ``paginas=None``, o aviso sai quando ela chega ao teto
    (:meth:`BuscaComTeto.avisar_contagem_no_teto`). Sem ``busca.lista_acima_do_teto``, o portal lista tudo ou nada.

    Com ``busca.listas_da_janela``, o gancho lê a página 1 que quem chamou abriu (``primeira``), que a decisão da
    divisão pediu ou que as ``paginas`` pedem; com a seleção sem a página 1 e sem ``primeira``, as ``paginas`` saem
    direto do laço comum (o portal de índice abre a busca e passa ``primeira``). No laço comum, ``listas_da_janela``
    lê o índice antes da contagem e as ``paginas`` de cada lista saem em sequência; falha numa lista, com página de
    lista anterior já baixada, levanta ``ColetaParcialError`` com tudo o que veio.

    Args:
        busca: A busca e o portal que a corta.
        paginas: A seleção (1-based); ``None`` baixa todas.
        inicio: A data inicial da busca, em ``AAAA-MM-DD``; ``None`` ou vazia no limite aberto.
        fim: A data final, inclusiva, no mesmo formato.
        opcoes: ``auto_chunk``, ``primeira`` e ``retomada``; ver :class:`OpcoesDaColeta`.

    Returns:
        As páginas baixadas, na ordem de :func:`baixar_dividindo_por_data` ou na ordem pedida.
    """
    primeira, retomada = opcoes.primeira, opcoes.retomada
    if (decidida := _decidida_na_pasta(busca, paginas, inicio, fim, opcoes)) is not None:  # [] também decide
        return decidida

    buscar = functools.partial(busca.buscar, inicio, fim)
    intervalo = intervalo_com_primeira(primeira)
    dividir = paginas is None and opcoes.auto_chunk
    if (teto := busca.teto_do_laco) is not None:  # antes de qualquer pedido, também o da página 1 das listas
        recusar_alem_do_teto(paginas, teto, tribunal=busca.tribunal)
    if not dividir and not _le_listas(busca, paginas, primeira):
        return _LacoComum(busca, paginas, intervalo).baixar_lista(buscar, primeira, retomada)
    if primeira is None:
        primeira = _abrir_busca(busca, buscar, intervalo, retomada, dividir=dividir)
    total = busca.contar_resultados(primeira)
    if dividir and total is not None and _divide(busca, total, (inicio, fim), retomada):
        return _iniciar_divisao(busca, inicio, fim, primeira, retomada)
    listas = _listas_da_busca(busca, primeira, intervalo)  # a recusa do portal precede o erro de contagem ausente
    if listas is None:
        return _LacoComum(busca, paginas, intervalo).baixar_lista(buscar, primeira, retomada)
    laco = _LacoComum(busca, paginas, intervalo, busca.exigir_total(total, "da busca"))
    return laco.baixar_listas(listas, retomada)


def _divide(
    busca: BuscaComTeto, total: int, janela: tuple[str | None, str | None], retomada: Retomada | None
) -> bool:
    """Se a busca vai à divisão: passa do alcance, ou é dividida em dias (``busca.por_dia``).

    A pasta que já tem páginas da busca sem divisão segue sem ela: os dias não valem baixá-la de novo.
    """
    if busca.passa_do_alcance(total):
        return True
    inicio, fim = janela
    if not (inicio and fim) or (retomada is not None and retomada.gravadas()):
        return False
    return busca.divide_em_dias(total, date.fromisoformat(inicio), date.fromisoformat(fim))


def _decidida_na_pasta(
    busca: BuscaComTeto[_Pagina], paginas: Paginas | None, inicio: str | None, fim: str | None,
    opcoes: OpcoesDaColeta[_Pagina],
) -> list[_Pagina] | None:
    """O que a pasta da retomada já decide: a divisão iniciada segue, e o laço comum completo volta vazio.

    ``None`` sem pasta ou quando ela não decide: a página 1 escolhe entre a divisão e o laço comum.
    """
    if (retomada := opcoes.retomada) is None:
        return None
    if retomada.tem_divisao:
        return baixar_dividindo_por_data(busca, inicio, fim, primeira=opcoes.primeira, retomada=retomada)
    if opcoes.primeira is None and _laco_ja_completo(retomada, busca, paginas):
        return []
    return None


def _le_listas(busca: BuscaComTeto, paginas: Paginas | None, primeira: object) -> bool:
    """Se o laço comum passa a página 1 ao gancho de listas: a que quem chamou abriu, ou a que a seleção pede."""
    return busca.listas_da_janela is not None and (primeira is not None or pagina_pedida(paginas, 1))


def _listas_da_busca(
    busca: BuscaComTeto[_Pagina], primeira: _Pagina, intervalo: IntervaloEntrePedidos
) -> ListasDaJanela[_Pagina] | None:
    """As listas que ``busca.listas_da_janela`` lê na página 1 da busca sem divisão; ``None`` sem gancho ou lista."""
    if busca.listas_da_janela is None:
        return None
    pedir = functools.partial(pedir_com_pausa, intervalo, busca.sleep_time)
    return busca.listas_da_janela(primeira, JanelaDaColeta(None, pedir))


def _abrir_busca(
    busca: BuscaComTeto[_Pagina], buscar: Callable[[int], _Pagina], intervalo: IntervaloEntrePedidos,
    retomada: Retomada | None, *, dividir: bool,
) -> _Pagina:
    """A página 1 da busca; com a ``retomada`` do laço comum, a falha com página gravada vira ``ColetaParcialError``.

    É o que o laço comum faz quando abre a busca ele mesmo (``baixar_paginas_pedidas``). Na busca que pode ir à
    divisão (``dividir``), a falha sobe como veio, como antes da escolha.
    """
    try:
        return pedir_com_pausa(intervalo, busca.sleep_time, buscar, 1)
    except Exception as exc:
        if retomada is not None and not dividir:
            retomada.levantar_parcial(exc, lambda: busca.parse([]))
        raise


def _iniciar_divisao(
    busca: BuscaComTeto[_Pagina], inicio: str | None, fim: str | None, primeira: _Pagina, retomada: Retomada | None,
) -> list[_Pagina]:
    if retomada is not None and (n_paginas := retomada.descartar(incluir_subpartes=True)):
        avisar(
            f"{busca.tribunal}: a busca passou do teto desde a sessão que começou a pasta {retomada.pasta}, que a "
            f"baixava sem divisão. As {n_paginas} página(s) gravadas saem do resultado, e a busca é baixada de "
            "novo, dividida por data."
        )
    return baixar_dividindo_por_data(busca, inicio, fim, primeira=primeira, retomada=retomada)


def _laco_ja_completo(retomada: Retomada, busca: BuscaComTeto, paginas: Paginas | None) -> bool:
    """``True`` se a coleta sem divisão já está completa na pasta (sem necessidade de pedir a página 1)."""
    teto = busca.teto_do_laco
    if coleta_completa(retomada, paginas, teto, repassadas=busca.repassadas):
        return True
    filhas = retomada.filhas() if busca.listas_da_janela is not None else None
    if not filhas:
        return False
    return all(
        coleta_completa(retomada.parte(chave), paginas, teto)
        for chave in filhas
        if chave is not None
    )


@dataclass
class _LacoComum(Generic[_Pagina]):
    """Estado compartilhado por todas as listas da busca sem divisão."""

    busca: BuscaComTeto[_Pagina]
    paginas: Paginas | None
    intervalo: IntervaloEntrePedidos
    total_do_indice: int | None = None
    baixadas: list[_Pagina] = field(default_factory=list)
    avisou_do_teto: bool = False

    def _contagem(self, pagina: _Pagina) -> Contagem[int]:
        lida = self.busca.contagem(pagina)
        total = lida.n_resultados if self.total_do_indice is None else self.total_do_indice
        if not self.avisou_do_teto:
            self.avisou_do_teto = self.busca.avisar_contagem_no_teto(self.paginas, total, lida.n_pags)
        return lida

    def baixar_lista(
        self,
        buscar: Callable[[int], _Pagina],
        primeira: _Pagina | None,
        retomada: Retomada | None,
        mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None,
        lida: Contagem[int] | None = None,
    ) -> list[_Pagina]:
        """As ``paginas`` de uma lista, a partir da ``primeira`` já baixada (ou da menor pedida, sem ela).

        ``lida`` é a contagem já lida na ``primeira``. A lista vazia aberta na
        ``primeira`` devolve a página 1, se pedida, sem pedir outra nem avisar
        das demais como fora do intervalo; com ``retomada``, ela vai para a
        pasta pelo laço comum.
        """
        busca = self.busca
        contagem: Contagem[int] | Callable[[_Pagina], Contagem[int]] = self._contagem
        if primeira is not None:
            contagem = lida or self._contagem(primeira)
            if contagem.n_resultados == 0 and retomada is None:
                conferencia = ConferenciaDePaginas(busca.tribunal, n_pags=1, n_resultados=0)
                conferencia.conferir_itens(1, busca.itens_da_pagina(primeira))
                return [primeira] if pagina_pedida(self.paginas, 1) else []
        return baixar_paginas_pedidas(
            self.paginas,
            buscar,
            contagem,
            OpcoesDoLaco(
                tribunal=busca.tribunal,
                ler_parcial=lambda paginas: busca.parse([*self.baixadas, *paginas]),
                sleep_time=busca.sleep_time,
                teto=busca.teto_do_laco,
                pagina_1=primeira,
                mensagem_parcial=mensagem_parcial,
                itens_da_pagina=busca.itens_da_pagina,
                itens=busca.nome_dos_itens,
                retomada=retomada,
                intervalo=self.intervalo,
                repasse=Repasse(busca.repassadas, busca.itens, busca.aviso_do_repasse) if busca.repassadas else None,
            ),
        )

    def baixar_listas(self, listas: ListasDaJanela[_Pagina], retomada: Retomada | None) -> list[_Pagina]:
        if listas.fora:
            raise ValueError(f"{self.busca.tribunal}: listas_da_janela devolveu 'fora' sem dia subdividido.")
        if not listas.listas:
            self._avisar_sem_lista()
        for lista in listas_do_indice(self.busca, listas.listas, retomada):
            parte = retomada.parte(lista.chave) if retomada is not None else None
            self.baixadas.extend(self.baixar_do_indice(lista, parte, varias=len(listas.listas) > 1))
        return self.baixadas

    def _avisar_sem_lista(self) -> None:
        """Avisa quando o índice sem lista a pedir está no teto: as listas podem ter sido cortadas nele."""
        busca, total = self.busca, self.total_do_indice or 0
        if busca.passa_do_alcance(total):
            avisar(
                f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e o portal só entrega os "
                f"{busca.alcance} primeiros; nenhum deles está nas listas pedidas, e o resultado sai vazio. Com "
                f"paginas=None e auto_chunk=True, a busca é dividida por {busca.rotulo} e baixada inteira."
            )

    def baixar_do_indice(self, lista: Lista[_Pagina], parte: Retomada | None, *, varias: bool) -> list[_Pagina]:
        """A página 1 conta a lista. Se falhar, preserva também as listas anteriores."""
        busca = self.busca
        if parte is not None and coleta_completa(parte, self.paginas, busca.teto_do_laco):
            return []

        def parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
            return lista.contexto.mensagem(faltando[0], faltando, len(self.baixadas) + n_baixadas, exc)

        pagina = 1
        try:
            primeira = pedir_com_pausa(self.intervalo, busca.sleep_time, lista.buscar, 1)
            lida = self._contagem(primeira)
            pagina = menor_pagina(self.paginas)
            return self.baixar_lista(lista.buscar, primeira, parte, parcial if varias else None, lida)
        except ColetaParcialError:
            raise
        except Exception as exc:
            if pagina == 1 and isinstance(exc, busca.recusas):
                raise
            if parte is not None:
                parte.levantar_parcial(exc, lambda: busca.parse([]), f"Parou na lista {lista.contexto.nome}.")
            else:
                texto = functools.partial(lista.contexto.mensagem, pagina, None, len(self.baixadas), exc)
                levantar_coleta_parcial(busca.parse, self.baixadas, exc, texto)
            raise
