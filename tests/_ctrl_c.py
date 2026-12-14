"""Ctrl-C de teste mandado quando a thread de quem chama ja espera o worker.

O sinal so sai com o worker preso e a thread de quem chama dentro da funcao
testada, ja depois do ``start`` do worker (conferido na pilha, e nao por prazo fixo, que sob
carga chegaria cedo demais). Vai a outra thread, como o SIGINT do terminal pode
ir no macOS. Usar com a fixture ``ctrl_c_ativo``.
"""
from __future__ import annotations

import signal
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import CodeType
from typing import Any


def _espera_o_worker(thread: int, codigo: CodeType) -> bool:
    """Diz se ``thread`` esta em ``codigo`` e ja passou do ``start`` do worker."""
    frame = sys._current_frames().get(thread)  # noqa: SLF001 - só a pilha diz onde a thread espera
    codigos = set()
    while frame is not None:
        codigos.add(frame.f_code)
        frame = frame.f_back
    return codigo in codigos and threading.Thread.start.__code__ not in codigos


@contextmanager
def ctrl_c_na_espera(preso: threading.Event, dentro_de: Callable[..., Any]) -> Iterator[list[str]]:
    """Manda o SIGINT quando ``preso`` estiver marcado e a thread atual esperar o worker.

    Entrar no bloco da thread que vai esperar, logo antes da chamada testada. Ao
    sair do bloco, o sinal que ainda nao saiu (teste que falhou antes) nao sai mais,
    para nao cair no teste seguinte.

    Args:
        preso: Marcado pelo worker falso quando fica preso.
        dentro_de: A funcao testada, que deve estar na pilha da thread que espera.
            Nao o helper de ``core``: contra o codigo de antes dele, o sinal nao
            sairia, e o teste falharia sem provar nada sobre o Ctrl-C.

    Yields:
        Lista, vazia se o sinal saiu, onde a thread do envio anota por que nao o mandou.
    """
    principal = threading.get_ident()
    encerrado = threading.Event()
    falhas: list[str] = []

    def ctrl_c() -> None:
        if not preso.wait(10):
            falhas.append("o worker nao chegou ao ponto em que fica preso")
            return
        limite = time.monotonic() + 10
        while not _espera_o_worker(principal, dentro_de.__code__):
            if encerrado.is_set() or time.monotonic() > limite:
                falhas.append("a thread principal nao chegou a esperar o worker")
                return
            time.sleep(0.01)
        if not encerrado.is_set():
            signal.pthread_kill(threading.get_ident(), signal.SIGINT)

    threading.Thread(target=ctrl_c, daemon=True).start()
    try:
        yield falhas
    finally:
        encerrado.set()
