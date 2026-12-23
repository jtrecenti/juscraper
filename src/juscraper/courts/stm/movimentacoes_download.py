"""Download das movimentações dos processos físicos do STM e das Auditorias, um processo por pedido.

O modal ``movimentacoes`` responde HTTP 200 vazio tanto ao processo sem
movimentação quanto a uma falha passageira do portal, sem nada que as
distinga. Por isso o lote dá duas rodadas
(:func:`~juscraper.courts.stm.lote.consultar_em_duas_rodadas`): a segunda
pede de novo, depois de uma pausa, o que veio vazio ou falhou por motivo
passageiro, e o que continua vazio sai com ``vazio`` ``True``. Na coleta dos
124.707 processos físicos de 05/12/2026, 744 vieram vazios e continuaram
vazios no segundo pedido: a segunda rodada é a guarda contra a falha
passageira, não a correção de uma falha observada.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from ...common.avisos import avisar
from ...core.failures import avisar_falhas, exemplos_do_aviso
from ...core.http import RequestFn
from ...utils.consulta_em_lote import LoteDeItens, consultar_processo
from ...utils.pagination import Retomada
from .download import BASE_URL, baixar_pagina, build_modal_params
from .lote import (
    MOTIVO_RESPOSTA_VAZIA,
    SEGUNDA_RODADA_JA_PEDIU,
    LoteEmDuasRodadas,
    consultar_em_duas_rodadas,
    id_do_portal_valido,
    separar_falhas_e_vazios,
)
from .movimentacoes_parse import ConsultaDeMovimentacoes, ler_movimentacoes, movimentacoes_parse_manager

logger = logging.getLogger("juscraper.stm")

MODAL_URL = BASE_URL.replace("consulta.php", "modal_feitos.php")


def _baixar_um(request_fn: RequestFn, id_processo: str) -> str:
    """O fragmento do modal, conferido; ``""`` quando não traz movimentação (vazio, ou só separadores).

    Raises:
        PaginaInesperadaError: A resposta não é o fragmento das movimentações.
        BotChallengeBlockedError: A página de bloqueio do WAF.
    """
    params = build_modal_params("feitos", id_processo, "movimentacoes")
    fragmento = baixar_pagina(request_fn, params, "movimentacoes", url=MODAL_URL)
    return fragmento if ler_movimentacoes(fragmento, id_processo=id_processo) else ""


def _consultar(request_fn: RequestFn, id_processo: str) -> ConsultaDeMovimentacoes:
    """A consulta de um processo, com a falha no motivo; o id inválido não chega aqui (``valido=`` do laço)."""
    fragmento, motivo = consultar_processo(
        lambda i: _baixar_um(request_fn, i), id_processo, tribunal="STM", logger=logger
    )
    if motivo is None and fragmento == "":
        return ConsultaDeMovimentacoes(id_processo, "", MOTIVO_RESPOSTA_VAZIA)
    return ConsultaDeMovimentacoes(id_processo, fragmento, motivo)


def movimentacoes_download_manager(
    ids: Sequence[Any],
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    metodo: str = "STMScraper.movimentacoes",
) -> list[ConsultaDeMovimentacoes]:
    """A consulta de cada processo, na ordem de ``ids``, em duas rodadas.

    As rodadas são as de
    :func:`~juscraper.courts.stm.lote.consultar_em_duas_rodadas`: a segunda,
    depois de uma pausa, pede de novo os processos que vieram vazios
    ou falharam por motivo passageiro. O bloqueio do WAF encerra o lote (os
    processos seguintes saem ``bloqueio_anti_bot``, sem pedido) e dispensa a
    segunda rodada. Ao fim, as falhas saem num ``UserWarning``, e as
    respostas que continuaram vazias, em outro.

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
    consultas, motivos = consultar_em_duas_rodadas(
        ids,
        LoteEmDuasRodadas(
            LoteDeItens(
                lambda id_processo: _consultar(request_fn, id_processo),
                lambda id_processo, motivo: ConsultaDeMovimentacoes(id_processo, None, motivo),
                sleep_time=sleep_time,
                valido=id_do_portal_valido,
                tabela_do_item=lambda _id_processo, consulta: movimentacoes_parse_manager([consulta]),
            ),
            "STM movimentações",
        ),
        retomada=retomada,
    )
    _avisar(ids, motivos, metodo)
    return consultas


def _avisar(ids: Sequence[Any], motivos: Sequence[str | None], metodo: str) -> None:
    """Um aviso com as falhas e outro com as respostas que continuaram vazias depois da segunda rodada."""
    falhas, vazios = separar_falhas_e_vazios(ids, motivos, "processo")
    avisar_falhas(
        falhas, metodo, "consulta(s) de movimentações", "Esses processos saem numa linha com o motivo_falha."
    )
    if vazios:
        avisar(
            f"{metodo}: o portal respondeu vazio a {len(vazios)} processo(s) "
            f"({', '.join(exemplos_do_aviso(vazios))}), que saem numa linha com vazio=True. O portal responde "
            f"vazio tanto ao processo sem movimentação quanto a uma falha passageira, e {SEGUNDA_RODADA_JA_PEDIU}; "
            "com retomada=, repetir a chamada com a mesma pasta pede só esses e os que falharam por motivo "
            "passageiro."
        )
