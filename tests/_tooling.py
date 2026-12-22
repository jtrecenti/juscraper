"""Operações mínimas compartilhadas pelos testes de scripts e gates."""

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType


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


def git_saida(raiz: Path, *argumentos: str) -> str:
    """Executa Git no repositório temporário e devolve stdout sem espaço externo."""
    return subprocess.run(
        ["git", *argumentos], cwd=raiz, check=True, capture_output=True, encoding="utf-8",
    ).stdout.strip()
