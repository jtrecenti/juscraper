"""Download das movimentações dos processos físicos do STM e das Auditorias, um processo por pedido.

O modal ``movimentacoes`` responde HTTP 200 vazio tanto ao processo sem
movimentação quanto a uma falha passageira do portal, sem nada que as
distinga. Por isso o lote dá duas rodadas: a segunda pede de novo, depois de
uma pausa, o que veio vazio ou falhou por motivo passageiro, e o que continua
vazio sai com ``vazio`` ``True``. Na coleta dos 124.707 processos físicos de
05/12/2026, 744 vieram vazios e continuaram vazios no segundo pedido: a
segunda rodada é a guarda contra a falha passageira, não a correção de uma
falha observada.
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from typing import Any, TypeGuard

import pandas as pd
from tqdm.auto import tqdm

from ...core.avisos import avisar
from ...core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVOS_DEFINITIVOS,
    avisar_falhas,
    consultar_em_lote,
    consultar_processo,
    exemplos_do_aviso,
)
from ...utils.pagination import Retomada
from .download import BASE_URL, conferir_bloqueio
from .movimentacoes_parse import (
    MOTIVO_RESPOSTA_VAZIA,
    ConsultaDeMovimentacoes,
    ler_movimentacoes,
    movimentacoes_parse_manager,
)

logger = logging.getLogger("juscraper.stm")

MODAL_URL = BASE_URL.replace("consulta.php", "modal_feitos.php")

#: Pausa, em segundos, antes da segunda rodada, a dos processos que vieram vazios ou falharam.
PAUSA_ANTES_DA_SEGUNDA_RODADA = 5.0

_ID_PROCESSO = re.compile(r"[0-9a-f]{32}")


def build_movimentacoes_params(id_processo: str) -> dict[str, str]:
    """Parâmetros do modal de movimentações de um processo."""
    return {"search_filter_option": "feitos", "uuid": id_processo, "doc_type": "movimentacoes"}


def id_valido(id_processo: object) -> TypeGuard[str]:
    """Se ``id_processo`` tem a forma do id do portal (32 dígitos hexadecimais), como o de ``listar_processos``."""
    return isinstance(id_processo, str) and _ID_PROCESSO.fullmatch(id_processo) is not None


def _baixar_um(request_fn: Callable[..., Any], id_processo: str) -> str:
    """O fragmento do modal, conferido; ``""`` quando não traz movimentação (vazio, ou só separadores).

    Raises:
        PaginaInesperadaError: A resposta não é o fragmento das movimentações.
        BotChallengeBlockedError: A página de bloqueio do WAF.
    """
    resp = request_fn(
        "GET",
        MODAL_URL,
        perfil="movimentacoes",
        params=build_movimentacoes_params(id_processo),
        on_response=conferir_bloqueio,
    )
    resp.encoding = "utf-8"  # o modal pode vir sem charset, e o requests leria latin-1
    fragmento: str = resp.text
    return fragmento if ler_movimentacoes(fragmento, id_processo=id_processo) else ""


def _consultar(request_fn: Callable[..., Any], id_processo: object) -> ConsultaDeMovimentacoes:
    """A consulta de um processo, com a falha no motivo; o id inválido sai sem pedido."""
    if not id_valido(id_processo):
        return ConsultaDeMovimentacoes(id_processo, None, MOTIVO_ENTRADA_INVALIDA)
    fragmento, motivo = consultar_processo(
        lambda i: _baixar_um(request_fn, i), id_processo, tribunal="STM", logger=logger
    )
    if motivo is None and fragmento == "":
        return ConsultaDeMovimentacoes(id_processo, "", MOTIVO_RESPOSTA_VAZIA)
    return ConsultaDeMovimentacoes(id_processo, fragmento, motivo)


def _tabela_do_item(_id_processo: object, consulta: ConsultaDeMovimentacoes) -> pd.DataFrame:
    return movimentacoes_parse_manager([consulta])


def _repetir(consulta: ConsultaDeMovimentacoes) -> bool:
    """Se a segunda rodada pede o processo de novo: veio vazio ou falhou por motivo passageiro."""
    return consulta.motivo is not None and consulta.motivo not in MOTIVOS_DEFINITIVOS


def movimentacoes_download_manager(  # noqa: PLR0913 - o lote, o pedido, as pausas, a pasta e o aviso
    ids: Sequence[Any],
    *,
    request_fn: Callable[..., Any],
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    pausa: float = PAUSA_ANTES_DA_SEGUNDA_RODADA,
    metodo: str = "STMScraper.movimentacoes",
) -> list[ConsultaDeMovimentacoes]:
    """A consulta de cada processo, na ordem de ``ids``, em duas rodadas.

    A primeira pede cada processo. A segunda, depois de ``pausa`` segundos,
    pede de novo os que vieram vazios ou falharam por motivo passageiro, e a
    consulta nova substitui a da primeira. O bloqueio do WAF encerra o lote
    (os processos seguintes saem ``bloqueio_anti_bot``, sem pedido) e
    dispensa a segunda rodada. Ao fim, as falhas saem num ``UserWarning``, e
    as respostas que continuaram vazias, em outro.

    Com ``retomada`` (unidade ``item``), cada processo vai para a pasta como
    a tabela das suas movimentações. A resposta vazia fica no índice com o
    motivo interno :data:`MOTIVO_RESPOSTA_VAZIA`: uma nova chamada com a mesma
    pasta a pede outra vez, como as falhas passageiras. O bloqueio levanta
    ``ColetaParcialError``, como nas demais coletas retomáveis, e a nova
    chamada pede os que ficaram sem consulta. O retorno não serve nesse caso:
    a tabela sai da pasta.

    Raises:
        ColetaParcialError: Com ``retomada``, o bloqueio do WAF encerrou o
            lote com processos sem consulta.

    Returns:
        Sem ``retomada``, uma consulta por item de ``ids``, na ordem.
    """
    def lote(itens: Sequence[Any], descricao: str) -> list[ConsultaDeMovimentacoes]:
        return consultar_em_lote(
            tqdm(itens, desc=descricao),
            lambda id_processo: _consultar(request_fn, id_processo),
            lambda motivo: ConsultaDeMovimentacoes(None, None, motivo),
            sleep_time=sleep_time,
            retomada=retomada,
            tabela_do_item=_tabela_do_item,
        )

    consultas = lote(ids, "STM movimentações")
    if retomada is not None:
        motivos = _segunda_rodada_na_pasta(consultas, ids, retomada, lote, pausa)
    else:
        consultas = _segunda_rodada(consultas, ids, lote, pausa)
        motivos = [c.motivo for c in consultas]
    _avisar(ids, motivos, metodo)
    return consultas


_Lote = Callable[[Sequence[Any], str], list[ConsultaDeMovimentacoes]]
_SEGUNDA_RODADA = "STM movimentações (2ª rodada)"


def _bloqueado(consultas: list[ConsultaDeMovimentacoes]) -> bool:
    return any(c.motivo == MOTIVO_BLOQUEIO_ANTI_BOT for c in consultas)


def _segunda_rodada(
    consultas: list[ConsultaDeMovimentacoes], ids: Sequence[Any], lote: _Lote, pausa: float
) -> list[ConsultaDeMovimentacoes]:
    """As consultas, com a nova no lugar das que vieram vazias ou falharam por motivo passageiro, e o id da entrada."""
    repetir = [] if _bloqueado(consultas) else [i for i, consulta in enumerate(consultas) if _repetir(consulta)]
    if repetir:
        time.sleep(pausa)
        for i, consulta in zip(repetir, lote([ids[i] for i in repetir], _SEGUNDA_RODADA), strict=True):
            consultas[i] = consulta
    # O item que o encerramento deixou sem pedido sai da ``falha`` sem o id.
    return [c._replace(id_processo=i) for c, i in zip(consultas, ids, strict=True)]


def _segunda_rodada_na_pasta(
    consultas: list[ConsultaDeMovimentacoes], ids: Sequence[Any], retomada: Retomada, lote: _Lote, pausa: float
) -> list[str | None]:
    """A segunda rodada com a pasta, que pede de novo o que não está concluído; devolve o motivo final de cada id.

    O bloqueio, em qualquer rodada, levanta ``ColetaParcialError`` dentro de
    ``lote``: chegando aqui, todo id está na pasta.
    """
    if any(map(_repetir, consultas)):
        time.sleep(pausa)
        lote(ids, _SEGUNDA_RODADA)
    gravadas = retomada.gravadas()
    return [gravadas[posicao].motivo for posicao in range(1, len(ids) + 1)]


def _avisar(ids: Sequence[Any], motivos: Sequence[str | None], metodo: str) -> None:
    """Um aviso com as falhas e outro com as respostas que continuaram vazias depois da segunda rodada."""
    falhas = [f"processo {i}: {m}" for i, m in zip(ids, motivos, strict=True) if m and m != MOTIVO_RESPOSTA_VAZIA]
    avisar_falhas(
        falhas, metodo, "consulta(s) de movimentações", "Esses processos saem numa linha com o motivo_falha."
    )
    vazios = [str(i) for i, m in zip(ids, motivos, strict=True) if m == MOTIVO_RESPOSTA_VAZIA]
    if vazios:
        avisar(
            f"{metodo}: o portal respondeu vazio a {len(vazios)} processo(s) "
            f"({', '.join(exemplos_do_aviso(vazios))}), que saem numa linha com vazio=True. O portal responde "
            "vazio tanto ao processo sem movimentação quanto a uma falha passageira, e a segunda rodada já os "
            "pediu de novo, salvo se um bloqueio encerrou o lote; com retomada=, repetir a chamada com a mesma "
            "pasta pede só esses e os que falharam."
        )
