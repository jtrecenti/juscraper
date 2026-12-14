"""Testes de :func:`juscraper.core.thread_interrompivel.rodar_em_thread_interrompivel`, sem Playwright."""
import signal
import sys
import threading
import time

import pytest

from juscraper.core import thread_interrompivel
from juscraper.core.thread_interrompivel import rodar_em_thread_interrompivel


def _nunca_chamado() -> None:
    raise AssertionError("ao_interromper chamado sem interrupcao")


def test_devolve_o_resultado_do_worker_numa_thread_daemon():
    def funcao():
        thread = threading.current_thread()
        return thread.name, thread.daemon, thread is threading.main_thread()

    assert rodar_em_thread_interrompivel(funcao, nome="juscraper-teste", ao_interromper=_nunca_chamado) == (
        "juscraper-teste", True, False,
    )


@pytest.mark.parametrize("erro", [RuntimeError("falha do worker"), SystemExit(3)])
def test_relanca_o_erro_do_worker_como_veio(erro):
    def funcao():
        raise erro

    with pytest.raises(type(erro)) as capturado:
        rodar_em_thread_interrompivel(funcao, nome="juscraper-teste", ao_interromper=_nunca_chamado)

    assert capturado.value is erro


def _espera_o_worker(thread: int) -> bool:
    """Diz se ``thread`` esta no helper e ja passou do ``start`` do worker."""
    frame = sys._current_frames().get(thread)  # noqa: SLF001 - só a pilha diz onde a thread espera
    codigos = set()
    while frame is not None:
        codigos.add(frame.f_code)
        frame = frame.f_back
    return (
        thread_interrompivel.rodar_em_thread_interrompivel.__code__ in codigos
        and threading.Thread.start.__code__ not in codigos
    )


@pytest.mark.skipif(sys.platform == "win32", reason="signal.pthread_kill nao existe no Windows")
@pytest.mark.usefixtures("ctrl_c_ativo")
def test_ctrl_c_noutra_thread_interrompe_a_espera_e_chama_ao_interromper():
    """O SIGINT vai a outra thread, como o do terminal pode ir no macOS, com o worker preso."""
    preso, interrompido = threading.Event(), threading.Event()
    falha_do_envio: list[str] = []
    chamadas_na_principal: list[bool] = []

    def ao_interromper():
        chamadas_na_principal.append(threading.current_thread() is threading.main_thread())
        interrompido.set()

    def funcao():
        preso.set()
        interrompido.wait(10)

    def ctrl_c():
        if not preso.wait(10):
            falha_do_envio.append("o worker nao comecou")
            return
        limite = time.monotonic() + 10
        while not _espera_o_worker(principal):
            if time.monotonic() > limite:
                falha_do_envio.append("a thread principal nao chegou a esperar o worker")
                return
            time.sleep(0.01)
        signal.pthread_kill(threading.get_ident(), signal.SIGINT)

    principal = threading.get_ident()
    threading.Thread(target=ctrl_c, daemon=True).start()
    inicio = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            rodar_em_thread_interrompivel(funcao, nome="juscraper-teste", ao_interromper=ao_interromper)
        decorrido = time.monotonic() - inicio
    finally:
        interrompido.set()

    assert not falha_do_envio, falha_do_envio
    assert decorrido < 5
    assert chamadas_na_principal == [True]
