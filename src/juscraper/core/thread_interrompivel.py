"""Espera por um worker em outra thread sem perder o Ctrl-C de quem chama.

Todo trabalho bloqueante que roda fora da thread de quem chama passa por
:func:`rodar_em_thread_interrompivel` ou, quando o recurso fica preso à thread
que o abriu (o Chrome dos tokens de CAPTCHA), por :class:`ThreadDedicada`;
``tests/core/test_thread_interrompivel.py`` reprova ``threading.Thread`` e afins
em ``src/`` fora deste módulo.
"""
from __future__ import annotations

import math
import queue
import threading
from collections.abc import Callable
from time import monotonic
from types import TracebackType
from typing import Any, Generic, TypeVar, cast

T = TypeVar("T")

# Prefixo do nome de toda thread criada aqui; os testes acham os workers por ele.
PREFIXO_WORKER = "juscraper-"

# Intervalo, em segundos, entre as conferencias do Ctrl-C enquanto quem chama espera o worker.
_INTERVALO_CONFERENCIA_CTRL_C = 0.1


class PrazoDoWorkerEsgotadoError(Exception):
    """O worker passou do instante ``ate`` de :func:`rodar_em_thread_interrompivel` e ficou para tras."""


def _sem_limite() -> float:
    return math.inf


class _Pedido(Generic[T]):
    """Uma função para rodar noutra thread e, quando ela termina, o que devolveu ou levantou."""

    def __init__(self, funcao: Callable[[], T]) -> None:
        self.funcao = funcao
        self.pronto = threading.Event()
        self.resultado: T | None = None
        self.erro: BaseException | None = None

    def rodar(self) -> None:
        try:
            self.resultado = self.funcao()
        # Tudo, inclusive ``SystemExit``: o erro e levantado de novo na thread de quem chama.
        except BaseException as exc:  # noqa: BLE001 - ver acima
            self.erro = exc
        self.pronto.set()

    def devolver(self) -> T:
        """O que a função devolveu, ou o erro dela levantado como veio."""
        if self.erro is not None:
            raise self.erro
        return cast(T, self.resultado)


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
    pedido = _Pedido(funcao)
    worker = threading.Thread(target=pedido.rodar, name=PREFIXO_WORKER + nome, daemon=True)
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
    return pedido.devolver()


class ThreadDedicada:
    """Uma thread só, que roda as funções de quem chama na ordem, para um recurso preso a ela.

    O Chrome dos tokens de CAPTCHA fica aberto entre uma chamada e outra, e a
    conexão com ele lê uma resposta por vez. Com esta classe, ele vive numa
    thread daemon e quem chama segue na sua, com o resto da coleta (pedidos
    HTTP, pasta de retomada).

    :meth:`rodar` espera cada função como :func:`rodar_em_thread_interrompivel`,
    sem perder o Ctrl-C. A thread nasce no primeiro :meth:`rodar`; sem ele, nada
    roda, nem ``ao_fim``. :meth:`encerrar` roda ``ao_fim`` nela por último e a
    encerra; a saída do ``with`` o chama. Na saída normal, quem chama espera
    ``ao_fim``; na saída por exceção, chama ``ao_interromper`` e deixa
    ``ao_fim`` na fila, sem esperar.

    Args:
        nome: Nome da thread, depois de :data:`PREFIXO_WORKER`.
        ao_interromper: Pede à função em curso que pare, sem esperar por ela
            (Ctrl-C ou outra exceção de quem chama); pode ser chamado mais de uma vez.
        ao_fim: Libera o recurso, na própria thread.
    """

    def __init__(self, *, nome: str, ao_interromper: Callable[[], None], ao_fim: Callable[[], None]) -> None:
        """Guarda os ganchos; a thread só nasce no primeiro :meth:`rodar`."""
        self._nome = nome
        self._ao_interromper = ao_interromper
        self._ao_fim = ao_fim
        self._fila: queue.SimpleQueue[_Pedido[Any] | None] = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> ThreadDedicada:
        """Devolve a própria thread dedicada."""
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, erro: BaseException | None, rastro: TracebackType | None
    ) -> None:
        """Roda ``ao_fim`` na thread (esperando só na saída normal) e a encerra."""
        self.encerrar(esperar=tipo is None)

    def encerrar(self, *, esperar: bool) -> None:
        """Roda ``ao_fim`` na thread e a encerra; chamado uma vez, depois do último :meth:`rodar`.

        Args:
            esperar: Espera ``ao_fim``. Com ``False``, chama ``ao_interromper``
                e deixa ``ao_fim`` na fila: serve a quem não pode esperar, como
                a saída por exceção e o encerramento do processo.
        """
        if self._thread is None:
            return
        try:
            if esperar:
                self.rodar(self._ao_fim)
            else:
                self._ao_interromper()
                self._fila.put(_Pedido(self._ao_fim))
        finally:
            # Também se ``ao_fim`` falha ou a espera é interrompida: a thread não fica presa na fila.
            self._fila.put(None)

    def rodar(self, funcao: Callable[[], T]) -> T:
        """Roda ``funcao`` na thread dedicada e devolve o resultado, ou levanta o erro dela como veio."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._atender, name=PREFIXO_WORKER + self._nome, daemon=True)
            self._thread.start()
        pedido = _Pedido(funcao)
        self._fila.put(pedido)
        try:
            # ``wait`` curto em laço, pelo motivo do ``join`` de :func:`rodar_em_thread_interrompivel`.
            while not pedido.pronto.wait(_INTERVALO_CONFERENCIA_CTRL_C):
                pass
        except BaseException:
            self._ao_interromper()
            raise
        return pedido.devolver()

    def _atender(self) -> None:
        while (pedido := self._fila.get()) is not None:
            pedido.rodar()
