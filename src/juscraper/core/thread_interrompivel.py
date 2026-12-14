"""Espera por um worker em outra thread sem perder o Ctrl-C de quem chama.

Usado onde o Playwright sincrono precisa de uma thread sem o loop ativo do
Jupyter: a obtencao do cookie do WAF (:func:`juscraper.core.waf.obter_waf_token`)
e o login do PDPJ pelo gov.br
(:func:`juscraper.aggregators._pdpj_sso.login.obter_credencial_govbr`).
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

# Intervalo, em segundos, entre as conferencias do Ctrl-C enquanto quem chama espera o worker.
_INTERVALO_CONFERENCIA_CTRL_C = 0.1


def rodar_em_thread_interrompivel(
    funcao: Callable[[], T], *, nome: str, ao_interromper: Callable[[], None]
) -> T:
    """Roda ``funcao`` numa thread daemon e espera o resultado sem perder o Ctrl-C.

    A espera sem prazo nao ve o Ctrl-C que cai noutra thread (o macOS entrega o
    SIGINT a qualquer uma) ou logo antes do bloqueio; com ``join`` curto em laco,
    o sinal pendente e conferido a cada volta. A thread e daemon, para nao
    segurar a saida do interpretador.

    Args:
        funcao: O trabalho do worker, sem argumentos.
        nome: Nome da thread do worker.
        ao_interromper: Chamado quando a espera sai sem o worker ter terminado
            (Ctrl-C, ou outra excecao na thread de quem chama). Pede ao worker
            que pare; nao espera por ele, para devolver o controle na hora.

    Returns:
        O que ``funcao`` devolveu.

    Raises:
        BaseException: O erro de ``funcao``, inclusive ``SystemExit``, relancado
            como veio na thread de quem chama; ou a excecao que interrompeu a
            espera, depois de ``ao_interromper``.
    """
    resultado: list[T] = []
    erro: list[BaseException] = []

    def trabalhar() -> None:
        try:
            resultado.append(funcao())
        # Tudo, inclusive ``SystemExit``: o erro e levantado de novo na thread de quem chama.
        except BaseException as exc:  # noqa: BLE001
            erro.append(exc)

    worker = threading.Thread(target=trabalhar, name=nome, daemon=True)
    concluiu = False
    try:
        worker.start()
        while worker.is_alive():
            worker.join(_INTERVALO_CONFERENCIA_CTRL_C)
        concluiu = True
    finally:
        if not concluiu:
            ao_interromper()
    if erro:
        raise erro[0]
    return resultado[0]
