"""Testes de :func:`juscraper.core.thread_interrompivel.rodar_em_thread_interrompivel`, sem Playwright."""
import ast
import sys
import threading
import time
from pathlib import Path

import pytest

import juscraper
from juscraper.core.thread_interrompivel import rodar_em_thread_interrompivel
from tests import _ctrl_c
from tests._ctrl_c import ctrl_c_na_espera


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
                rodar_em_thread_interrompivel(funcao, nome="juscraper-teste", ao_interromper=ao_interromper)
            decorrido = time.monotonic() - inicio
        finally:
            interrompido.set()

    assert not falha_do_envio, falha_do_envio
    assert decorrido < 5
    assert chamadas_na_principal == [True]


_SRC = Path(juscraper.__file__).parent
_HELPER = _SRC / "core" / "thread_interrompivel.py"
# O que cria thread fora do helper: os modulos inteiros e, de ``threading``, as classes.
_MODULOS_DE_THREAD = ("_thread", "concurrent.futures", "multiprocessing")
_CLASSES_DE_THREAD = {"Thread", "Timer"}


def _ofensa(no: ast.AST) -> str | None:
    """O que ``no`` faz de proibido fora do helper, ou ``None``."""
    if isinstance(no, ast.Import | ast.ImportFrom):
        modulos = [a.name for a in no.names] if isinstance(no, ast.Import) else [no.module or ""]
        for modulo in modulos:
            if any(modulo == raiz or modulo.startswith(raiz + ".") for raiz in _MODULOS_DE_THREAD):
                return f"importa {modulo}"
    if isinstance(no, ast.ImportFrom) and no.module == "threading" and _CLASSES_DE_THREAD & {a.name for a in no.names}:
        return "importa Thread ou Timer"
    if (
        isinstance(no, ast.Attribute) and no.attr in _CLASSES_DE_THREAD
        and isinstance(no.value, ast.Name) and no.value.id == "threading"
    ):
        return f"usa threading.{no.attr}"
    if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "rodar_em_thread_interrompivel":
        nome = next((k.value for k in no.keywords if k.arg == "nome"), None)
        if not (isinstance(nome, ast.Constant) and str(nome.value).startswith("juscraper-")):
            return "worker sem nome juscraper-*"
    return None


def _ofensas_de_thread(arquivo: Path) -> list[str]:
    """Criacao de thread e chamadas ao helper com ``nome`` fora de ``juscraper-*``, por linha."""
    ofensas = [
        (no.lineno, f"{arquivo.relative_to(_SRC)}:{no.lineno} {achado}")
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8")))
        if isinstance(no, ast.stmt | ast.expr) and (achado := _ofensa(no))
    ]
    return [texto for _, texto in sorted(ofensas)]


def test_thread_em_src_so_pelo_helper():
    """Gate: toda thread de ``src/`` nasce e e esperada em ``rodar_em_thread_interrompivel``.

    O worker se chama ``juscraper-*``, o nome que a fixture ``_sem_worker_vivo`` procura.
    """
    ofensas = [o for arquivo in sorted(_SRC.rglob("*.py")) if arquivo != _HELPER for o in _ofensas_de_thread(arquivo)]
    assert not ofensas, ofensas


def test_gate_acusa_thread_fora_do_helper(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "_SRC", tmp_path)
    arquivo = tmp_path / "novo.py"
    arquivo.write_text(
        "import threading\nfrom concurrent.futures import ThreadPoolExecutor\nfrom threading import Timer\n"
        "threading.Thread(target=f).start()\nthreading.Event()\n"
        "rodar_em_thread_interrompivel(f, nome='worker', ao_interromper=g)\n",
        encoding="utf-8",
    )

    assert _ofensas_de_thread(arquivo) == [
        "novo.py:2 importa concurrent.futures",
        "novo.py:3 importa Thread ou Timer",
        "novo.py:4 usa threading.Thread",
        "novo.py:6 worker sem nome juscraper-*",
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
