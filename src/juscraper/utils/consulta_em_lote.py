"""O laço de itens comum: consulta cada item na ordem da entrada até o lote ser encerrado.

:func:`consultar_em_lote` é a orquestração dos lotes de CNJs e de linhas
(:mod:`juscraper.utils.lote`, os raspadores com uma linha por processo): a
espera entre consultas, a barra de progresso, o encerramento pelo motivo e a
pasta de ``retomada``. O motivo e o destino de cada falha vêm de
:mod:`juscraper.core.failures`.
"""
from __future__ import annotations

import contextlib
import copy
import logging
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, Generic, Protocol, TypeVar

from juscraper.common.avisos import avisar
from juscraper.common.celula import rotulo_da_celula
from juscraper.common.sob_demanda import tqdm
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVOS_QUE_ENCERRAM,
    capturar_falha_do_item,
    exemplos_do_aviso,
    motivo_de_varios_pedidos,
    resposta_final,
)
from juscraper.core.intervalo import IntervaloEntrePedidos

if TYPE_CHECKING:
    import pandas as pd

    from juscraper.utils.pagination.chaves import PaginaGravada
    from juscraper.utils.pagination.retomada import Retomada

logger = logging.getLogger(__name__)

_Bruto = TypeVar("_Bruto")


def consultar_processo(
    buscar: Callable[[str], _Bruto | None],
    cnj: str,
    *,
    tribunal: str,
    logger: logging.Logger,
) -> tuple[_Bruto | None, str | None]:
    """``(bruto, motivo)`` da busca de um CNJ, com a falha no motivo em vez de exceção.

    O motivo é o de :func:`~juscraper.core.failures.motivo_do_item`. O
    processo que a fonte não devolveu (``buscar`` deu ``None``) sai ``nao_encontrado``.
    """
    with capturar_falha_do_item() as falha:
        bruto = buscar(cnj)
        return bruto, MOTIVO_NAO_ENCONTRADO if bruto is None else None
    logger.warning("%s: erro ao consultar %s: %s", tribunal, cnj, falha.exc)
    return None, falha.motivo


class _ComMotivo(Protocol):
    @property
    def motivo(self) -> str | None: ...


_Consulta = TypeVar("_Consulta", bound=_ComMotivo)
_Item = TypeVar("_Item")


def seguidos(motivo: str, vezes: int) -> Callable[[Sequence[_ComMotivo]], bool]:
    """O ``encerrar`` de :class:`LoteDeItens` que acaba o lote nas últimas ``vezes`` consultas com ``motivo``.

    Insistir num serviço que está recusando (o captcha, o limite de
    requisições) só prolonga a recusa.
    """

    def encerrar(consultas: Sequence[_ComMotivo]) -> bool:
        ultimas = consultas[-vezes:]
        return len(ultimas) == vezes and all(consulta.motivo == motivo for consulta in ultimas)

    return encerrar


@dataclass(frozen=True)
class LoteDeItens(Generic[_Item, _Consulta]):
    """O que muda entre os lotes de :func:`consultar_em_lote`: a consulta de um item e os ganchos do laço.

    Attributes:
        consultar: Consulta de um item. A falha do item vem no ``motivo`` do
            resultado; uma exceção propaga e descarta o lote.
        falha: Resultado do item sem consulta, com o motivo: o que ``valido``
            recusa e o que o encerramento deixou para trás.
        sleep_time: Intervalo mínimo, em segundos, do fim de uma consulta ao começo da seguinte.
        encerrar: Recebe as consultas feitas até aqui e diz se o lote acaba.
        segue: Chamado depois da consulta com motivo de
            :data:`~juscraper.core.failures.MOTIVOS_QUE_ENCERRAM`: verdadeiro,
            a falha só vale para parte dos itens (um dos servidores que a
            consulta usa), e o motivo não encerra o lote.
        valido: Diz se o item pode ser consultado; sem ele, todos podem.
        tabela_do_item: A tabela do item, ou as tabelas por nome (o motivo sai
            da primeira); obrigatória com ``retomada``.
        motivo_na_pasta: O motivo que a pasta guarda, quando não é o ``motivo``
            da consulta (:meth:`juscraper.core.pecas.ConsultaComPecas.motivo_na_pasta`).
        refazer: Com ``retomada``, diz se o item já gravado sem falha é
            consultado de novo, pela ``Retomada`` e pela posição dele (1-based):
            o download cujo arquivo sumiu do destino.
        sem_dados: Com ``retomada``, diz, pela (primeira) tabela de
            ``tabela_do_item``, se o item está sem os dados dele (o processo
            não achado, ou cuja consulta ou parse falhou). A consulta refeita
            sem dados de um item gravado com dados não substitui a linha
            gravada: ela fica na pasta, e o item volta na retomada seguinte
            se ainda for refeito (ver :func:`consultar_em_lote`).
    """

    consultar: Callable[[_Item], _Consulta]
    falha: Callable[[_Item, str | None], _Consulta]
    _: KW_ONLY
    sleep_time: float
    encerrar: Callable[[list[_Consulta]], bool] | None = None
    segue: Callable[[], bool] | None = None
    valido: Callable[[_Item], bool] | None = None
    tabela_do_item: Callable[[_Item, _Consulta], pd.DataFrame | Mapping[str, pd.DataFrame]] | None = None
    motivo_na_pasta: Callable[[_Consulta], str | None] | None = None
    refazer: Callable[[Retomada, int], bool] | None = None
    sem_dados: Callable[[pd.DataFrame], bool] | None = None


def consultar_em_lote(
    cnjs: Collection[_Item],
    lote: LoteDeItens[_Item, _Consulta],
    *,
    retomada: Retomada | None = None,
    descricao: str | None = None,
) -> list[_Consulta]:
    """A consulta de cada CNJ, na ordem da entrada, até o lote ser encerrado: o laço de itens comum.

    A consulta com motivo de :data:`~juscraper.core.failures.MOTIVOS_QUE_ENCERRAM` (salvo ``lote.segue``
    verdadeiro), ou ``lote.encerrar`` verdadeiro, encerra o lote: cada item seguinte recebe ``lote.falha(item, motivo)``
    com o motivo da última consulta, sem pedido. O item que ``lote.valido``
    recusa sai ``lote.falha(item, MOTIVO_ENTRADA_INVALIDA)``, sem consulta nem
    espera. ``falha`` é chamada na ordem da entrada, no lugar do item.

    O texto (o CNJ) que se repete em ``cnjs`` é consultado uma vez: a repetição sai com uma cópia da consulta
    feita, sem pedido nem espera. A que falhou por motivo passageiro é refeita.

    Com ``retomada``, cada item vai para a pasta na posição dele (1-based); o já
    gravado sem falha ou com motivo de :data:`~juscraper.core.failures.MOTIVOS_DEFINITIVOS` não é pedido
    de novo nem entra no retorno, salvo o gravado sem falha que ``lote.refazer`` manda refazer. O lote
    encerrado com itens sem consulta levanta ``ColetaParcialError`` (causa :class:`LoteEncerradoError`).
    Com ``lote.sem_dados``, o item refeito (o que ``refazer`` manda refazer ou o gravado com motivo passageiro)
    cuja consulta volta sem dados mantém a linha gravada, se ela tinha os dados, e sai num ``UserWarning`` ao
    fim: a consulta que falha ou não acha o item não apaga o que a pasta já tem.

    Args:
        cnjs: Itens a consultar (CNJs ou linhas de um DataFrame).
        lote: A consulta de um item e os ganchos do laço; ver :class:`LoteDeItens`.
        retomada: A pasta da coleta retomável (``baixar_com_retomada``).
        descricao: O texto da barra de progresso; sem ele, não há barra. A barra se fecha na saída, também
            quando uma falha sobe (ver ``tests/test_barras_de_progresso.py``).

    Raises:
        TypeError: ``retomada`` sem ``lote.tabela_do_item``.
        ColetaParcialError: Com ``retomada``, o lote encerrado com itens sem consulta.
    """
    pasta = None
    if retomada is not None:
        if lote.tabela_do_item is None:
            raise TypeError("consultar_em_lote: a retomada exige 'tabela_do_item', a tabela que vai para a pasta.")
        pasta = _PastaDoLote(retomada, retomada.gravadas(), lote.tabela_do_item)
    intervalo = IntervaloEntrePedidos()
    espera = partial(intervalo.pedido, lote.sleep_time) if lote.sleep_time else contextlib.nullcontext
    consultas: list[_Consulta] = []
    feitas: dict[str, _Consulta] = {}
    avisar_mantidos = contextlib.nullcontext() if pasta is None else pasta.avisar_mantidos(descricao)
    with avisar_mantidos, tqdm(cnjs, desc=descricao, disable=descricao is None) as barra:
        pendentes = _itens_pendentes(barra, pasta, lote.refazer)
        for posicao, cnj in pendentes:
            consulta = _consulta_sem_repetir(cnj, lote, espera, feitas)
            consultas.append(consulta)
            pelo_motivo = consulta.motivo in MOTIVOS_QUE_ENCERRAM and not (lote.segue is not None and lote.segue())
            parar = pelo_motivo or (lote.encerrar is not None and lote.encerrar(consultas))
            if pasta is not None:
                pasta.gravar(lote, posicao, cnj, consulta)
            if parar:
                _completar_lote(consultas, pendentes, lote, retomada)
                break
    return consultas


@dataclass
class _PastaDoLote(Generic[_Item, _Consulta]):
    """A pasta de ``retomada`` no laço: as unidades gravadas antes dele e os itens cuja linha gravada ficou."""

    retomada: Retomada
    gravados: dict[int, PaginaGravada]
    tabela_do_item: Callable[[_Item, _Consulta], pd.DataFrame | Mapping[str, pd.DataFrame]]
    mantidos: list[str] = field(default_factory=list)

    def gravar(self, lote: LoteDeItens[_Item, _Consulta], posicao: int, item: _Item, consulta: _Consulta) -> None:
        """Grava a consulta do item; a refeita sem dados de um item gravado com dados vai para ``mantidos``."""
        tabela = self.tabela_do_item(item, consulta)
        motivo = _motivo_do_item(tabela, _motivo_da_consulta(lote, consulta))
        if lote.sem_dados is not None and posicao in self.gravados and lote.sem_dados(_primeira_tabela(tabela)):
            gravada = self.retomada.tabela_gravada(posicao)
            if gravada is not None and not lote.sem_dados(gravada):
                self.mantidos.append(f"{rotulo_da_celula(item)}: {motivo or 'não achado'}")
                return
        self.retomada.gravar(posicao, tabela, None, motivo=motivo)

    @contextlib.contextmanager
    def avisar_mantidos(self, descricao: str | None) -> Iterator[None]:
        """Um ``UserWarning`` com os itens mantidos; no lote que para em erro, uma nota do erro.

        A nota, e não o aviso, para o aviso tornado erro (``-W error``) não tomar o lugar do erro do lote.
        """
        try:
            yield
        except BaseException as exc:
            if self.mantidos:
                exc.add_note(self._mensagem(descricao))
            raise
        if self.mantidos:
            avisar(self._mensagem(descricao))

    def _mensagem(self, descricao: str | None) -> str:
        return (
            f"{descricao or 'Retomada'}: a consulta refeita voltou sem os dados de {len(self.mantidos)} item(ns) "
            f"já gravado(s) na pasta: {'; '.join(exemplos_do_aviso(self.mantidos))}. A linha gravada fica na "
            "pasta, e a retomada seguinte pede o item de novo se ele ainda for refeito."
        )


def _consulta_do_item(
    item: _Item,
    lote: LoteDeItens[_Item, _Consulta],
    espera: Callable[[], contextlib.AbstractContextManager[object]],
) -> _Consulta:
    """A consulta do item, dentro da ``espera``; o que ``valido`` recusa sai ``falha(item, "entrada_invalida")``."""
    if lote.valido is not None and not lote.valido(item):
        return lote.falha(item, MOTIVO_ENTRADA_INVALIDA)
    with espera():
        return lote.consultar(item)


def _motivo_da_consulta(lote: LoteDeItens[_Item, _Consulta], consulta: _Consulta) -> str | None:
    """O ``motivo`` da consulta, ou o que ``lote.motivo_na_pasta`` lê dela (o da peça que falhou)."""
    return consulta.motivo if lote.motivo_na_pasta is None else lote.motivo_na_pasta(consulta)


def _consulta_sem_repetir(
    item: _Item,
    lote: LoteDeItens[_Item, _Consulta],
    espera: Callable[[], contextlib.AbstractContextManager[object]],
    feitas: dict[str, _Consulta],
) -> _Consulta:
    """A consulta do item, ou uma cópia da que está em ``feitas`` para o mesmo texto, sem pedido nem espera.

    Só entra em ``feitas`` a consulta que repetir não muda: a sem falha ou com motivo definitivo.
    """
    if not isinstance(item, str):
        return _consulta_do_item(item, lote, espera)
    if item in feitas:
        return copy.deepcopy(feitas[item])
    consulta = _consulta_do_item(item, lote, espera)
    motivo = _motivo_da_consulta(lote, consulta)
    if resposta_final(motivo):
        feitas[item] = consulta
    return consulta


def _completar_lote(
    consultas: list[_Consulta],
    pendentes: Iterator[tuple[int, _Item]],
    lote: LoteDeItens[_Item, _Consulta],
    retomada: Retomada | None,
) -> None:
    """Preenche os itens pendentes com o motivo da última consulta (ou ``entrada_invalida``), sem pedido."""
    motivo = consultas[-1].motivo
    logger.warning("O lote para (%s): os itens seguintes saem sem pedido.", motivo)
    feitas = len(consultas)
    consultas.extend(
        lote.falha(item, MOTIVO_ENTRADA_INVALIDA if lote.valido is not None and not lote.valido(item) else motivo)
        for _, item in pendentes
    )
    if retomada is not None and len(consultas) > feitas:
        retomada.levantar_parcial(LoteEncerradoError(motivo, len(consultas) - feitas))


class LoteEncerradoError(RuntimeError):
    """O lote retomável parou antes do fim, com itens sem consulta: a ``__cause__`` do ``ColetaParcialError``."""

    def __init__(self, motivo: str | None, sem_consulta: int) -> None:
        """Monta a mensagem com o motivo do encerramento e quantos itens ficaram sem consulta."""
        causa = f"em {motivo}" if motivo else "pelo critério de encerramento"
        super().__init__(f"o lote parou {causa}, e {sem_consulta} item(ns) ficaram sem consulta")
        self.motivo, self.sem_consulta = motivo, sem_consulta


def _motivo_do_item(tabelas: pd.DataFrame | Mapping[str, pd.DataFrame], motivo: str | None) -> str | None:
    """O motivo que a pasta guarda para o item: o da coluna de falha da tabela, se houver, ou o da consulta.

    Dos motivos diferentes, os das linhas e o da consulta, vale o de
    :func:`~juscraper.core.failures.motivo_de_varios_pedidos`.
    O parse acrescenta motivo, não apaga. Do item com várias tabelas, vale a primeira.
    """
    tabela = _primeira_tabela(tabelas)
    if COLUNA_MOTIVO_FALHA not in tabela.columns:
        return motivo
    return motivo_de_varios_pedidos(*tabela[COLUNA_MOTIVO_FALHA].dropna().astype(str), motivo)


def _primeira_tabela(tabelas: pd.DataFrame | Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """A tabela do item, ou a primeira das tabelas por nome."""
    return next(iter(tabelas.values())) if isinstance(tabelas, Mapping) else tabelas


def _itens_pendentes(
    cnjs: Iterable[_Item], pasta: _PastaDoLote[_Item, Any] | None, refazer: Callable[[Retomada, int], bool] | None
) -> Iterator[tuple[int, _Item]]:
    """Itens ainda sem consulta, com falha passageira ou que ``refazer`` manda refazer, na posição original."""
    gravados = {} if pasta is None else pasta.gravados
    for posicao, cnj in enumerate(cnjs, start=1):
        gravado = gravados.get(posicao)
        if gravado is not None and resposta_final(gravado.motivo):
            sem_falha = gravado.motivo is None
            if not (sem_falha and refazer is not None and pasta is not None and refazer(pasta.retomada, posicao)):
                continue
        yield posicao, cnj


def linhas_de_processos(
    cnjs: list[str],
    brutos: Sequence[_Bruto | None],
    motivos: list[str | None],
    *,
    parse: Callable[[_Bruto], dict[str, Any]],
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    """Uma linha por CNJ, com ``id_cnj`` e :data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`.

    O bruto ``None``, ou que ``parse`` recusa, vira linha só com ``id_cnj`` e o
    motivo (o do download ou o de :func:`~juscraper.core.failures.motivo_do_item`); o lote segue.
    """
    rows: list[dict[str, Any]] = []
    for cnj, bruto, motivo_download in zip(cnjs, brutos, motivos, strict=True):
        record: dict[str, Any] = {}
        motivo = motivo_download
        if bruto is not None:
            with capturar_falha_do_item() as falha:
                record = parse(bruto)
            if falha.falhou:
                logger.warning("Erro ao parsear detalhe de %s: %s", cnj, falha.exc)
                motivo = motivo or falha.motivo
        rows.append({**record, "id_cnj": cnj, COLUNA_MOTIVO_FALHA: motivo})
    return rows
