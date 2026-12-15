"""Ctrl-C de teste mandado quando a thread de quem chama ja espera o worker.

O sinal so sai com o worker preso e a thread de quem chama dentro da funcao
testada, ja depois do ``start`` do worker (conferido na pilha, e nao por prazo fixo, que sob
carga chegaria cedo demais). Vai a outra thread, como o SIGINT do terminal pode
ir no macOS. Usar com a fixture ``ctrl_c_ativo``. E o unico jeito de mandar o
Ctrl-C nos testes, inclusive no subprocesso (``CONTRIBUTING.md`` > **Espera
interrompivel pelo navegador**).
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

# Prazo, em segundos, para cada passo que o teste espera: o worker ficar preso, a thread de
# quem chama chegar a espera e o worker terminar ao sair do bloco. So limita a falha.
_PRAZO = 10.0


def _espera_o_worker(thread: int, codigo: CodeType) -> bool:
    """Diz se ``thread`` esta em ``codigo`` e ja passou do ``start`` do worker."""
    frame = sys._current_frames().get(thread)  # noqa: SLF001 - só a pilha diz onde a thread espera
    codigos = set()
    while frame is not None:
        codigos.add(frame.f_code)
        frame = frame.f_back
    return codigo in codigos and threading.Thread.start.__code__ not in codigos


def esperar_que_terminem(threads: set[threading.Thread]) -> list[str]:
    """Espera as ``threads`` sairem de ``threading.enumerate()`` e devolve o nome das que ficaram.

    A lista de threads, e nao ``is_alive``: ate o Python 3.12, o ``join``
    interrompido pelo Ctrl-C marca o worker como encerrado com ele ainda rodando
    (bpo-45274), mas a thread so sai da lista quando termina de fato.
    """
    limite = time.monotonic() + _PRAZO
    while time.monotonic() < limite:
        vivas = threads & set(threading.enumerate())
        if not vivas:
            return []
        time.sleep(0.01)
    return sorted(thread.name for thread in threads & set(threading.enumerate()))


@contextmanager
def ctrl_c_na_espera(
    preso: threading.Event,
    dentro_de: Callable[..., Any],
    *,
    ao_enviar: Callable[[], None] | None = None,
) -> Iterator[list[str]]:
    """Manda o SIGINT quando ``preso`` estiver marcado e a thread atual esperar o worker.

    Entrar no bloco da thread que vai esperar, logo antes da chamada testada. Ao
    sair do bloco, o sinal que ainda nao saiu (teste que falhou antes) nao sai mais,
    para nao cair no teste seguinte. O bloco que sai sem erro espera terminar o
    worker e a thread do envio: nenhum dos dois segue vivo enquanto o ``mocker``
    desfaz os patches ou no teste seguinte. Por isso o teste libera dentro do
    bloco o worker preso; o erro que sai do bloco (no subprocesso que mede a
    saida do interpretador, o proprio Ctrl-C) dispensa a espera.

    Args:
        preso: Marcado pelo worker falso quando fica preso.
        dentro_de: A funcao testada, que deve estar na pilha da thread que espera.
            Nao o helper de ``core``: contra o codigo de antes dele, o sinal nao
            sairia, e o teste falharia sem provar nada sobre o Ctrl-C.
        ao_enviar: Chamado na thread do envio logo antes do sinal. Default ``None``.

    Yields:
        Lista, vazia se o sinal saiu, onde a thread do envio anota por que nao o mandou.

    Raises:
        AssertionError: Ao sair do bloco sem erro, se o worker ou a thread do
            envio ainda estiverem vivos depois do prazo.
    """
    principal = threading.get_ident()
    encerrado = threading.Event()
    falhas: list[str] = []
    antes = set(threading.enumerate())

    def ctrl_c() -> None:
        limite = time.monotonic() + _PRAZO
        while not (preso.is_set() and _espera_o_worker(principal, dentro_de.__code__)):
            if encerrado.is_set() or time.monotonic() > limite:
                motivo = "a thread principal nao chegou a esperar o worker" if preso.is_set() else (
                    "o worker nao chegou ao ponto em que fica preso"
                )
                falhas.append(motivo)
                return
            time.sleep(0.01)
        if not encerrado.is_set():
            if ao_enviar is not None:
                ao_enviar()
            signal.pthread_kill(threading.get_ident(), signal.SIGINT)

    envio = threading.Thread(target=ctrl_c, name="ctrl-c-de-teste", daemon=True)
    envio.start()
    try:
        yield falhas
    finally:
        encerrado.set()
    envio.join(_PRAZO)
    novas = set(threading.enumerate()) - antes - {envio}
    vivas = esperar_que_terminem(novas)
    if envio.is_alive():
        vivas.append(envio.name)
    assert not vivas, f"threads vivas depois do teste: {vivas}"
