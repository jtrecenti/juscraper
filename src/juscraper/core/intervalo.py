"""Intervalo mínimo entre pedidos a um mesmo serviço.

É por aqui que passa toda pausa de ``sleep_time`` entre dois pedidos ao
portal: o ``time.sleep`` com o
``sleep_time`` fora deste módulo reprova em ``tests/core/test_pausa_entre_pedidos.py``.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from time import monotonic  # importado: o teste troca este relógio sem trocar o do processo
from typing import ParamSpec, Self, TypeVar

_Pagina = TypeVar("_Pagina")
_Args = ParamSpec("_Args")


class IntervaloEntrePedidos:
    """Guarda o fim do último pedido e espera o que falta do intervalo antes do próximo.

    Quem compartilha o objeto compartilha a espera: um por instância de
    raspador separa só os pedidos dela (eSAJ); um na classe separa os de todas
    as instâncias do processo, para o serviço que limita por cliente (TSE).
    Uma trava cobre a espera e o pedido: threads que compartilham o objeto
    fazem um pedido por vez. A trava é reentrante: o pedido aninhado em outro
    do mesmo objeto, na mesma thread (a tentativa dentro da página do laço),
    não trava, e encontra o intervalo já cumprido pelo de fora.
    """

    def __init__(self) -> None:
        """Começa sem pedido anterior: o primeiro não espera."""
        self._ultimo: float | None = None
        self._trava = threading.RLock()

    def __getstate__(self) -> dict[str, float | None]:
        """O fim do último pedido, sem a trava, que não vai para ``pickle`` nem para ``copy.deepcopy``.

        Todo raspador HTTP guarda um intervalo; com a trava no estado, nenhum
        aceitaria ``pickle`` (um worker de ``multiprocessing``) nem ``deepcopy``.
        """
        return {"_ultimo": self._ultimo}

    def __setstate__(self, estado: dict[str, float | None]) -> None:
        """A cópia espera a partir do mesmo último pedido, com uma trava própria, livre."""
        self._ultimo = estado["_ultimo"]
        self._trava = threading.RLock()

    @contextmanager
    def pedido(self, intervalo: float) -> Generator[None, None, None]:
        """Contexto de um pedido, a ``intervalo`` segundos ou mais do fim do anterior.

        A espera só completa o que falta: o processamento entre um pedido e
        outro abate dela, o tempo de resposta não. O pedido que falha também
        conta, e o de ``intervalo`` zero também, sem esperar: o seguinte, com
        outro intervalo (a repetição do Falcão), conta do fim dele.
        """
        with self._trava:
            if self._ultimo is not None and intervalo:
                espera = intervalo - (monotonic() - self._ultimo)
                if espera > 0:
                    time.sleep(espera)
            try:
                yield
            finally:
                self._ultimo = monotonic()

    def pedir(self, intervalo: float, buscar: Callable[[int], _Pagina], pagina: int) -> _Pagina:
        """A ``pagina`` de ``buscar``, num :meth:`pedido`."""
        with self.pedido(intervalo):
            return buscar(pagina)

    def em_cada(self, intervalo: float, pedir: Callable[_Args, _Pagina]) -> Callable[_Args, _Pagina]:
        """``pedir`` com um :meth:`pedido` em cada chamada.

        Para a busca que, dentro da página do laço, faz outro pedido antes (a lista de opções do formulário).
        """
        def _com_pausa(*args: _Args.args, **kwargs: _Args.kwargs) -> _Pagina:
            with self.pedido(intervalo):
                return pedir(*args, **kwargs)

        return _com_pausa

    @classmethod
    def depois_de(cls, primeira: object) -> Self:
        """O intervalo de uma coleta; a ``primeira`` página, se quem chamou já a baixou, conta como o último pedido."""
        novo = cls()
        if primeira is not None:
            novo.marcar_pedido()
        return novo

    def marcar_pedido(self) -> None:
        """Conta como o anterior um pedido feito fora do objeto, que acabou agora.

        Para o pedido que não passa por :meth:`pedido` e precede um que passa:
        a página 1 que abriu a busca, os envelopes antes das peças.
        """
        with self._trava:
            self._ultimo = monotonic()
