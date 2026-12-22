"""Testes de :func:`juscraper.core.thread_interrompivel.rodar_em_thread_interrompivel`, sem Playwright."""
import ast
import sys
import threading
import time

import pytest

from juscraper.core.thread_interrompivel import rodar_em_thread_interrompivel
from tests import _ctrl_c
from tests._ast_do_pacote import arvores_do_pacote, importa_modulo, nos_da_arvore
from tests._ctrl_c import ctrl_c_na_espera


def _nunca_chamado() -> None:
    raise AssertionError("ao_interromper chamado sem interrupcao")


def test_devolve_o_resultado_do_worker_numa_thread_daemon():
    def funcao():
        thread = threading.current_thread()
        return thread.name, thread.daemon, thread is threading.main_thread()

    assert rodar_em_thread_interrompivel(funcao, nome="teste", ao_interromper=_nunca_chamado) == (
        "juscraper-teste", True, False,
    )


@pytest.mark.parametrize("erro", [RuntimeError("falha do worker"), SystemExit(3)])
def test_relanca_o_erro_do_worker_como_veio(erro):
    def funcao():
        raise erro

    with pytest.raises(type(erro)) as capturado:
        rodar_em_thread_interrompivel(funcao, nome="teste", ao_interromper=_nunca_chamado)

    assert capturado.value is erro


@pytest.mark.skipif(sys.platform == "win32", reason="signal.pthread_kill nao existe no Windows")
@pytest.mark.usefixtures("ctrl_c_ativo")
def test_ctrl_c_noutra_thread_interrompe_a_espera_e_chama_ao_interromper():
    """O SIGINT vai a outra thread, como o do terminal pode ir no macOS, com o worker preso."""
    preso, interrompido = threading.Event(), threading.Event()
    chamadas_na_principal: list[bool] = []

    def ao_interromper():
        chamadas_na_principal.append(threading.current_thread() is threading.main_thread())
        interrompido.set()

    def funcao():
        preso.set()
        interrompido.wait(10)

    inicio = time.monotonic()
    with ctrl_c_na_espera(preso, rodar_em_thread_interrompivel) as falha_do_envio:
        try:
            with pytest.raises(KeyboardInterrupt):
                rodar_em_thread_interrompivel(funcao, nome="teste", ao_interromper=ao_interromper)
            decorrido = time.monotonic() - inicio
        finally:
            interrompido.set()

    assert not falha_do_envio, falha_do_envio
    assert decorrido < 5
    assert chamadas_na_principal == [True]


_HELPER = "core/thread_interrompivel.py"
# O que cria thread fora do helper: os modulos (``threading.Thread`` conta tambem
# o ``from threading import Thread``) e os atalhos do asyncio que rodam a funcao num executor.
_MODULOS_DE_THREAD = ("_thread", "concurrent.futures", "multiprocessing", "threading.Thread", "threading.Timer")
_ATALHOS_DE_THREAD = {"to_thread", "run_in_executor"}


def _ofensas(rel: str, arvore: ast.AST) -> list[str]:
    ofensas = []
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.Import | ast.ImportFrom):
            if modulo := next((m for m in _MODULOS_DE_THREAD if importa_modulo(no, m)), None):
                ofensas.append((no.lineno, f"{rel}:{no.lineno}: importa {modulo}"))
        elif isinstance(no, ast.Attribute) and (
            no.attr in _ATALHOS_DE_THREAD
            or (no.attr in {"Thread", "Timer"} and isinstance(no.value, ast.Name) and no.value.id == "threading")
        ):
            ofensas.append((no.lineno, f"{rel}:{no.lineno}: usa {no.attr}"))
    return [texto for _, texto in sorted(ofensas)]


def test_thread_em_src_so_pelo_helper():
    """Gate: toda thread de ``src/`` nasce e e esperada em ``rodar_em_thread_interrompivel``."""
    ofensas = [o for rel, arvore in arvores_do_pacote().items() if rel != _HELPER for o in _ofensas(rel, arvore)]

    assert not ofensas, (
        "Rode o trabalho em thread por rodar_em_thread_interrompivel "
        "(o join sem prazo não vê o Ctrl-C que o macOS entrega a outra thread, e o helper chama o "
        "ao_interromper de quem chama):\n" + "\n".join(ofensas)
    )


def test_gate_acusa_cada_forma_de_thread():
    trecho = ast.parse(
        "import threading\n"
        "from concurrent.futures import ThreadPoolExecutor\n"
        "from threading import Timer\n"
        "threading.Thread(target=f).start()\n"
        "threading.Event()\n"
        "from concurrent import futures\n"
        "asyncio.to_thread(f)\n"
        "import _thread\n"
    )

    assert _ofensas("x.py", trecho) == [
        "x.py:2: importa concurrent.futures",
        "x.py:3: importa threading.Timer",
        "x.py:4: usa Thread",
        "x.py:6: importa concurrent.futures",
        "x.py:7: usa to_thread",
        "x.py:8: importa _thread",
    ]


def test_bloco_do_ctrl_c_reprova_worker_que_sobrevive(monkeypatch):
    """O teste que deixa o worker preso ao sair de ``ctrl_c_na_espera`` falha, e nao contamina o seguinte."""
    monkeypatch.setattr(_ctrl_c, "_PRAZO", 0.2)
    liberar = threading.Event()
    worker = threading.Thread(target=liberar.wait, name="juscraper-teste", daemon=True)
    try:
        with (
            pytest.raises(AssertionError, match="juscraper-teste"),
            ctrl_c_na_espera(threading.Event(), rodar_em_thread_interrompivel),
        ):
            worker.start()
    finally:
        liberar.set()
