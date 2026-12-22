"""Espera por um worker em outra thread sem perder o Ctrl-C de quem chama.

Todo trabalho bloqueante que roda fora da thread de quem chama passa por
:func:`rodar_em_thread_interrompivel`; ``tests/core/test_thread_interrompivel.py`` reprova
``threading.Thread`` e afins em ``src/`` fora deste módulo.
"""
from __future__ import annotations

import math
import threading
from collections.abc import Callable
from time import monotonic
from typing import TypeVar

T = TypeVar("T")

# Prefixo do nome de toda thread criada aqui; os testes acham os workers por ele.
PREFIXO_WORKER = "juscraper-"

# Intervalo, em segundos, entre as conferencias do Ctrl-C enquanto quem chama espera o worker.
_INTERVALO_CONFERENCIA_CTRL_C = 0.1


class PrazoDoWorkerEsgotadoError(Exception):
    """O worker passou do instante ``ate`` de :func:`rodar_em_thread_interrompivel` e ficou para tras."""


def _sem_limite() -> float:
    return math.inf


def rodar_em_thread_interrompivel(
    funcao: Callable[[], T],
    *,
    nome: str,
    ao_interromper: Callable[[], None],
    ate: Callable[[], float] | None = None,
) -> T:
    """Roda ``funcao`` numa thread daemon e espera o resultado sem perder o Ctrl-C.

    A espera é um ``join`` curto em laço: o ``join`` sem prazo não vê o Ctrl-C
    que cai noutra thread (o macOS entrega o SIGINT a qualquer uma).

    Args:
        funcao: O trabalho do worker, sem argumentos.
        nome: Nome da thread do worker, depois de :data:`PREFIXO_WORKER`.
        ao_interromper: Chamado quando a espera sai sem o worker ter terminado
            (Ctrl-C, ``ate`` passado ou outra exceção); pede ao worker que pare,
            sem esperar por ele.
        ate: Devolve o instante (``time.monotonic``) até o qual quem chama
            espera o worker; relido a cada volta. ``None`` espera até ele terminar.

    Returns:
        O que ``funcao`` devolveu.

    Raises:
        PrazoDoWorkerEsgotadoError: O worker seguia rodando no instante ``ate``.
        BaseException: O erro de ``funcao``, como veio, ou a exceção que
            interrompeu a espera.
    """
    resultado: list[T] = []
    erro: list[BaseException] = []

    def trabalhar() -> None:
        try:
            resultado.append(funcao())
        # Tudo, inclusive ``SystemExit``: o erro e levantado de novo na thread de quem chama.
        except BaseException as exc:  # noqa: BLE001 - ver acima
            erro.append(exc)

    worker = threading.Thread(target=trabalhar, name=PREFIXO_WORKER + nome, daemon=True)
    ate = ate or _sem_limite
    try:
        worker.start()
        while worker.is_alive() and (restante := ate() - monotonic()) > 0:
            worker.join(min(_INTERVALO_CONFERENCIA_CTRL_C, restante))
    except BaseException:
        ao_interromper()
        raise
    if worker.is_alive():
        ao_interromper()
        raise PrazoDoWorkerEsgotadoError(f"o worker {worker.name} passou do prazo")
    if erro:
        raise erro[0]
    return resultado[0]
