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
from collections.abc import Callable, Generator
from contextlib import contextmanager
from types import CodeType
from typing import Any

from juscraper.core.thread_interrompivel import PREFIXO_WORKER

# Prazo, em segundos, de cada passo que o teste espera; so limita a falha.
_PRAZO = 10.0


def _espera_o_worker(thread: int, codigo: CodeType) -> bool:
    """Diz se ``thread`` esta em ``codigo`` e ja passou do ``start`` do worker."""
    frame = sys._current_frames().get(thread)  # noqa: SLF001 - só a pilha diz onde a thread espera
    codigos = set()
    while frame is not None:
        codigos.add(frame.f_code)
        frame = frame.f_back
    return codigo in codigos and threading.Thread.start.__code__ not in codigos


def esperar_que_terminem(antes: set[threading.Thread], *outras: threading.Thread) -> list[str]:
    """Espera terminarem os workers novos desde ``antes`` e as ``outras``; devolve o nome das que ficaram.

    Pela lista de threads, e nao por ``is_alive``, que depois do ``join``
    interrompido nao vale ate o Python 3.12 (bpo-45274).
    """
    workers = {t for t in set(threading.enumerate()) - antes if t.name.startswith(PREFIXO_WORKER)}
    threads = workers | set(outras)
    limite = time.monotonic() + _PRAZO
    intervalo = threading.Event()  # e nao ``time.sleep``, que o teste troca ou limita (conftest)
    while (vivas := threads & set(threading.enumerate())) and time.monotonic() < limite:
        intervalo.wait(0.01)
    return sorted(thread.name for thread in vivas)


@contextmanager
def ctrl_c_na_espera(
    preso: threading.Event, dentro_de: Callable[..., Any], *, ao_enviar: Callable[[], None] = lambda: None
) -> Generator[list[str], None, None]:
    """Manda o SIGINT quando ``preso`` estiver marcado e a thread atual esperar o worker.

    Entrar no bloco da thread que vai esperar, logo antes da chamada testada, e
    liberar dentro dele o worker preso. Ao sair, o sinal que ainda nao saiu nao
    sai mais; sem erro, o bloco reprova se o worker ou o envio seguirem vivos.

    Args:
        preso: Marcado pelo worker falso quando fica preso.
        dentro_de: A funcao testada, que deve estar na pilha da thread que espera.
            Nao o helper de ``core``: contra o codigo de antes dele, o sinal nao
            sairia, e o teste falharia sem provar nada sobre o Ctrl-C.
        ao_enviar: Chamado na thread do envio logo antes do sinal; o subprocesso
            do PDPJ marca nele o inicio da medicao, que cobre tambem o atraso da entrega.

    Yields:
        Lista, vazia se o sinal saiu, onde a thread do envio anota por que nao o mandou.
    """
    principal = threading.get_ident()
    encerrado = threading.Event()
    falhas: list[str] = []
    antes = set(threading.enumerate())

    def ctrl_c() -> None:
        limite = time.monotonic() + _PRAZO
        while not (preso.is_set() and _espera_o_worker(principal, dentro_de.__code__)):
            if encerrado.is_set() or time.monotonic() > limite:
                if preso.is_set():
                    falhas.append("a thread principal nao chegou a esperar o worker")
                else:
                    falhas.append("o worker nao chegou ao ponto em que fica preso")
                return
            encerrado.wait(0.01)
        ao_enviar()
        # O Windows não tem ``pthread_kill``, e lá os testes que usam este contexto são pulados;
        # a condição à parte deixa o mypy no Windows ver o ramo como inalcançável.
        if sys.platform != "win32":
            if not encerrado.is_set():
                signal.pthread_kill(threading.get_ident(), signal.SIGINT)

    envio = threading.Thread(target=ctrl_c, name="ctrl-c-de-teste", daemon=True)
    envio.start()
    try:
        yield falhas
    finally:
        encerrado.set()
    vivas = esperar_que_terminem(antes, envio)
    assert not vivas, f"threads vivas depois do teste: {vivas}"
