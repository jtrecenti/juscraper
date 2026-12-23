"""Operações mínimas compartilhadas pelos testes de scripts e gates."""

import contextlib
import importlib.util
import io
import subprocess
import sys
from collections.abc import Callable, Hashable, Iterable
from pathlib import Path
from types import ModuleType, SimpleNamespace


def carregar_script(nome: str, caminho: Path) -> ModuleType:
    """Importa um script pelo caminho com nome isolado, sem chamar ``main``."""
    spec = importlib.util.spec_from_file_location(nome, caminho)
    assert spec is not None
    assert spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    # Registrado antes de executar, como no import normal: o ``@dataclass`` com
    # anotações em texto procura o módulo em ``sys.modules`` (até o Python 3.13).
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def executar_main(funcao_main: Callable[[], int | None], script: Path, *argumentos: str) -> SimpleNamespace:
    """Chama ``main()`` de um script no próprio processo capturando saída e código de retorno."""
    stdout, stderr = io.StringIO(), io.StringIO()
    argv_anterior = sys.argv
    sys.argv = [str(script), *argumentos]
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            codigo = funcao_main()
    except SystemExit as saida:
        codigo = saida.code if isinstance(saida.code, int) else 1
    finally:
        sys.argv = argv_anterior
    return SimpleNamespace(
        returncode=0 if codigo is None else codigo, stdout=stdout.getvalue(), stderr=stderr.getvalue(),
    )


def git_saida(raiz: Path, *argumentos: str) -> str:
    """Executa Git no repositório temporário e devolve stdout sem espaço externo."""
    return subprocess.run(
        ["git", *argumentos], cwd=raiz, check=True, capture_output=True, encoding="utf-8",
    ).stdout.strip()


def exigir_sem_sobra(nome: str, excecoes: Iterable[Hashable], usadas: Iterable[Hashable]) -> None:
    """Reprova a entrada de ``excecoes`` que o gate já não usa: a lista de exceção só diminui.

    ``usadas`` são as chaves que o gate acha no código ou nos samples, com exceção ou sem ela. A entrada que não casa
    com nenhuma delas esconderia o próximo caso igual, e sai da lista no PR que corrige o caso.
    """
    sobra = sorted(map(str, set(excecoes) - set(usadas)))
    if sobra:
        raise AssertionError(f"{nome}: exceção que o gate já não usa, tire-a da lista: {sobra}")
