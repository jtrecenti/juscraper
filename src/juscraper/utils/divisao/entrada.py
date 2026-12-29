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
from juscraper.common.contagem_previa import anotar_total, contando
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    Paginas,
    baixar_paginas_pedidas,
    coleta_completa,
    contagem_pelos_resultados,
    levantar_coleta_parcial,
    menor_pagina,
    pagina_pedida,
    recusar_alem_do_teto,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.repasse import Repasse

from .busca import BuscaComTeto, JanelaDaColeta, ListasDaJanela
from .coleta import baixar_dividindo_por_data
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
    (:meth:`BuscaComTeto.avisar_contagem_no_teto`). Com ``busca.acima_do_teto="nada"``, o portal lista tudo ou nada.

    Com ``busca.listas_da_janela``, o gancho lê a página 1 que quem chamou abriu (``primeira``), que a decisão da
    divisão pediu ou que as ``paginas`` pedem; com a seleção sem a página 1 e sem ``primeira``, as ``paginas`` saem
    direto do laço comum (o portal de índice abre a busca e passa ``primeira``). No laço comum, ``listas_da_janela``
    lê o índice antes da contagem e as ``paginas`` de cada lista saem em sequência; falha numa lista, com página de
    lista anterior já baixada, levanta ``ColetaParcialError`` com tudo o que veio.

    Com ``count_only=True`` (:mod:`~juscraper.common.contagem_previa`), a página 1 só dá o total, também acima do teto.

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
    if contando():
        _anotar_total(busca, inicio, fim, opcoes)
        return []
    if retomada is not None:
        if retomada.tem_divisao:
            return baixar_dividindo_por_data(busca, inicio, fim, primeira=primeira, retomada=retomada)
        if primeira is None and _laco_ja_completo(retomada, busca, paginas):
            return []

    buscar = functools.partial(busca.buscar, inicio, fim)
    laco = _LacoComum(busca, paginas, IntervaloEntrePedidos.depois_de(primeira))
    dividir = paginas is None and opcoes.auto_chunk
    recusar_alem_do_teto(paginas, busca.teto_do_laco, tribunal=busca.tribunal)  # antes de pedir a página 1 das listas
    le_listas = busca.listas_da_janela is not None and (primeira is not None or pagina_pedida(paginas, 1))
    if not dividir and not le_listas:
        return laco.baixar_lista(buscar, primeira, retomada)
    if primeira is None:
        primeira = _abrir_busca(busca, buscar, laco.intervalo, retomada, dividir=dividir)
    total = busca.contar_resultados(primeira)
    if dividir and total is not None and _divide(busca, total, (inicio, fim), retomada):
        return _iniciar_divisao(busca, (inicio, fim), primeira, total, retomada)
    return laco.baixar_aberta(buscar, primeira, total, retomada)


def _anotar_total(
    busca: BuscaComTeto[_Pagina], inicio: str | None, fim: str | None, opcoes: OpcoesDaColeta[_Pagina]
) -> None:
    """Entrega ao ``count_only`` o total da página 1.

    O da contagem que parou no teto é um mínimo. O que passa do teto é um máximo se a coleta não divide a busca.
    """
    primeira = busca.buscar(inicio, fim, 1) if opcoes.primeira is None else opcoes.primeira
    # A conferência da coleta (linhas a mais que o total levantam), sem os links de última página: a página pedida
    # na contagem pode ser menor que ``por_pagina``, e a conta deles seria outra (TJBA).
    total = contagem_pelos_resultados(
        busca.contar_resultados(primeira),
        resultados_por_pagina=busca.por_pagina,
        tribunal=busca.tribunal,
        n_linhas=busca.n_itens(primeira),
    ).n_resultados
    if busca.contagem_parou(total):
        ressalva = f"O {busca.tribunal} para de contar em {busca.teto_da_contagem}: a busca pode ter mais resultados."
        anotar_total(total, "minimo", ressalva)
    elif not opcoes.auto_chunk and busca.corta(total):
        entrega = "não entrega nada" if busca.acima_do_teto == "nada" else f"só entrega os {busca.alcance} primeiros"
        ressalva = f"Sem auto_chunk, o {busca.tribunal} {entrega} de uma busca deste tamanho."
        anotar_total(total, "maximo", ressalva)
    else:
        anotar_total(total)


def _divide(
    busca: BuscaComTeto, total: int, janela: tuple[str | None, str | None], retomada: Retomada | None
) -> bool:
    """Se a busca vai à divisão: passa do alcance, ou é dividida em dias (``busca.por_dia``).

    A pasta que já tem páginas da busca sem divisão segue sem ela, salvo se o portal corta a busca: a divisão que só
    poupa pedidos ou diz a data não vale baixá-la de novo. Com outro total, as páginas se perdem de todo jeito.
    """
    if busca.corta(total):
        return True
    if retomada is not None and retomada.gravadas() and retomada.total() == total:
        return False
    if busca.passa_do_alcance(total):
        return True
    inicio, fim = janela
    if not (inicio and fim):
        return False
    return busca.divide_em_dias(total, date.fromisoformat(inicio), date.fromisoformat(fim))


def _abrir_busca(
    busca: BuscaComTeto[_Pagina], buscar: Callable[[int], _Pagina], intervalo: IntervaloEntrePedidos,
    retomada: Retomada | None, *, dividir: bool,
) -> _Pagina:
    """A página 1 da busca; com a ``retomada`` do laço comum, a falha com página gravada vira ``ColetaParcialError``.

    É o que o laço comum faz quando abre a busca ele mesmo (``baixar_paginas_pedidas``). Na busca que pode ir à
    divisão (``dividir``), a falha sobe como veio, como antes da escolha.
    """
    try:
        return intervalo.pedir(busca.sleep_time, buscar, 1)
    except Exception as exc:
        if retomada is not None and not dividir:
            retomada.levantar_parcial(exc, lambda: busca.parse([]))
        raise


def _iniciar_divisao(
    busca: BuscaComTeto[_Pagina], janela: tuple[str | None, str | None], primeira: _Pagina, total: int,
    retomada: Retomada | None,
) -> list[_Pagina]:
    if retomada is not None and (n_paginas := retomada.descartar(incluir_subpartes=True)):
        mudou = "passou do teto" if busca.corta(total) else "mudou de total"
        avisar(
            f"{busca.tribunal}: a busca {mudou} desde a sessão que começou a pasta {retomada.pasta}, que a "
            f"baixava sem divisão. As {n_paginas} página(s) gravadas saem do resultado, e a busca é baixada de "
            "novo, dividida por data."
        )
    return baixar_dividindo_por_data(busca, *janela, primeira=primeira, retomada=retomada)


def _laco_ja_completo(retomada: Retomada, busca: BuscaComTeto, paginas: Paginas | None) -> bool:
    """``True`` se a coleta sem divisão já está completa na pasta (sem necessidade de pedir a página 1)."""
    teto = busca.teto_do_laco
    if coleta_completa(retomada, paginas, teto, repassadas=busca.repassadas):
        return True
    filhas = retomada.filhas() if busca.listas_da_janela is not None else None
    if not filhas:
        return False
    return all(coleta_completa(retomada.parte(chave), paginas, teto) for chave in filhas if chave is not None)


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

    def baixar_aberta(
        self, buscar: Callable[[int], _Pagina], primeira: _Pagina, total: int | None, retomada: Retomada | None
    ) -> list[_Pagina]:
        """As ``paginas`` da busca aberta na ``primeira``, que é a lista ou o índice das listas."""
        listas = self.ler_listas(primeira)  # a recusa do portal precede o erro de contagem ausente
        if listas is None:
            return self.baixar_lista(buscar, primeira, retomada)
        self.total_do_indice = self.busca.exigir_total(total, "da busca")
        return self.baixar_listas(listas, retomada)

    def ler_listas(self, primeira: _Pagina) -> ListasDaJanela[_Pagina] | None:
        """As listas que ``busca.listas_da_janela`` lê na página 1 da busca; ``None`` sem gancho ou lista."""
        busca = self.busca
        if busca.listas_da_janela is None:
            return None
        pedir = functools.partial(self.intervalo.pedir, busca.sleep_time)
        return busca.listas_da_janela(primeira, JanelaDaColeta(None, pedir))

    def baixar_listas(self, listas: ListasDaJanela[_Pagina], retomada: Retomada | None) -> list[_Pagina]:
        """As ``paginas`` de cada lista do índice, em sequência."""
        busca, total = self.busca, self.total_do_indice or 0
        if listas.fora:
            raise ValueError(f"{busca.tribunal}: listas_da_janela devolveu 'fora' sem dia subdividido.")
        if not listas.listas and busca.corta(total):  # as listas podem ter sido cortadas no teto
            avisar(
                f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e o portal só entrega os "
                f"{busca.alcance} primeiros; nenhum deles está nas listas pedidas, e o resultado sai vazio. Com "
                f"paginas=None e auto_chunk=True, a busca é dividida por {busca.rotulo} e baixada inteira."
            )
        for lista in listas_do_indice(busca, listas.listas, retomada):
            parte = retomada.parte(lista.chave) if retomada is not None else None
            if not coleta_completa(parte, self.paginas, busca.teto_do_laco):
                self.baixadas.extend(self.baixar_do_indice(lista, parte))
        return self.baixadas

    def baixar_do_indice(self, lista: Lista[_Pagina], parte: Retomada | None) -> list[_Pagina]:
        """A página 1 conta a lista. Se falhar, preserva também as listas anteriores."""
        busca = self.busca

        def parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
            return lista.mensagem(faltando[0], faltando, len(self.baixadas) + n_baixadas, exc)

        pagina = 1
        try:
            primeira = self.intervalo.pedir(busca.sleep_time, lista.buscar, 1)
            lida = self._contagem(primeira)
            pagina = menor_pagina(self.paginas)
            return self.baixar_lista(lista.buscar, primeira, parte, None if lista.unica else parcial, lida)
        except ColetaParcialError:
            raise
        except Exception as exc:
            if pagina == 1 and isinstance(exc, busca.recusas):
                raise
            if parte is not None:
                parte.levantar_parcial(exc, lambda: busca.parse([]), f"Parou na lista {lista.nome}.")
            else:
                texto = functools.partial(lista.mensagem, pagina, None, len(self.baixadas), exc)
                levantar_coleta_parcial(busca.parse, self.baixadas, exc, texto)
            raise
