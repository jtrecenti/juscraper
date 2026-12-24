"""O aviso ignorado pela classe no ``filterwarnings`` não pode importar raspador antes de a cobertura começar.

O pytest importa a classe de ``ignore::<módulo>.<Classe>`` quando lê a configuração, antes do ``pytest-cov``, e as
linhas de nível de módulo do que esse import puxa ficam fora da cobertura. Em 17/12/2026, o filtro pela classe do
TJBA, cujo pacote importa o raspador, derrubou a cobertura do CI de 98% para 91% (#1116).
"""
import functools
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

_PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
_FILTROS = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]["filterwarnings"]
_CLASSES = [partes[2] for f in _FILTROS if len(partes := f.split(":")) > 2 and partes[2].startswith("juscraper.")]


@functools.lru_cache(maxsize=1)
def _clientes_em_lote() -> list[str]:
    modulos = sorted({classe.rsplit(".", 1)[0] for classe in _CLASSES})
    codigo = (
        "import importlib, sys\n"
        f"for nome in {modulos!r}: importlib.import_module(nome)\n"
        "print('\\n'.join(m for m in sys.modules if m.endswith('.client')))\n"
    )
    return subprocess.run(
        [sys.executable, "-c", codigo], capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout.split()


@pytest.mark.parametrize("classe", _CLASSES)
def test_classe_do_filtro_nao_importa_raspador(classe: str) -> None:
    if not _clientes_em_lote():
        return
    modulo = classe.rsplit(".", 1)[0]
    codigo = f"import sys, {modulo}; print('\\n'.join(m for m in sys.modules if m.endswith('.client')))"
    comando = [sys.executable, "-c", codigo]
    saida = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert not saida.split(), (
        f"{classe} importa {saida.split()} antes da cobertura: filtre pelo texto do aviso ou ponha a classe num "
        "pacote cujo __init__.py não importe o raspador."
    )
