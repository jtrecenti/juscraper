"""Operações mínimas compartilhadas pelos testes de scripts e gates."""

import contextlib
import importlib.util
import io
import subprocess
import sys
from collections.abc import Callable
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
