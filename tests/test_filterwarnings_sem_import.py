"""Gate: as classes de aviso que o ``filterwarnings`` do ``pyproject.toml`` ignora carregam só o próprio módulo.

O pytest importa ``juscraper.<...>.exceptions`` para montar o filtro antes de a
cobertura começar. Se o ``__init__.py`` do pacote (ou o ``exceptions.py``)
importar o client, os módulos que ele carrega ficam com as linhas de definição
fora da medição: no #1138, a cobertura do CI caiu de 98% para 91%, e o
diagnóstico custou duas rodadas de CI. O ``__init__.py`` desses pacotes fica
vazio ou expõe o client por ``__getattr__`` tardio (TJPA).
"""
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
_ENTRADA = re.compile(r"^ignore::(juscraper(?:\.\w+)+)\.(\w+)$")


def _modulos_ignorados() -> list[str]:
    config = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    entradas = config["tool"]["pytest"]["ini_options"]["filterwarnings"]
    return [achado.group(1) for entrada in entradas if (achado := _ENTRADA.match(entrada))]


def _carregados_alem_dos_pacotes(*modulos: str) -> list[str]:
    """Os módulos do juscraper que importar ``modulos`` carrega, além deles e dos pacotes que os contêm."""
    codigo = (
        "import importlib, json, sys\n"
        f"for nome in {list(modulos)!r}: importlib.import_module(nome)\n"
        "print(json.dumps(sorted(nome for nome in sys.modules if nome.split('.')[0] == 'juscraper')))\n"
    )
    saida = subprocess.run(
        [sys.executable, "-c", codigo], capture_output=True, text=True, encoding="utf-8", check=True, timeout=60
    )
    esperados: set[str] = set()
    for modulo in modulos:
        partes = modulo.split(".")
        esperados.update(".".join(partes[:i]) for i in range(1, len(partes) + 1))
    return [nome for nome in json.loads(saida.stdout) if nome not in esperados]


def test_filterwarnings_ignora_classes_de_modulo_de_excecoes():
    modulos = _modulos_ignorados()

    assert modulos, "nenhuma entrada ignore::juscraper... no filterwarnings: a regex do gate parou de casar"
    assert all(modulo.endswith(".exceptions") for modulo in modulos), modulos


def test_modulo_do_aviso_ignorado_nao_carrega_o_client():
    modulos = _modulos_ignorados()
    if not _carregados_alem_dos_pacotes(*modulos):
        return
    extras = {modulo: _carregados_alem_dos_pacotes(modulo) for modulo in modulos}

    assert not {modulo: nomes for modulo, nomes in extras.items() if nomes}, (
        "O filterwarnings importa estes módulos antes da cobertura começar, e eles carregam outros módulos do "
        "juscraper, que ficam fora da medição. Deixe o __init__.py do pacote sem import (ou com __getattr__ "
        f"tardio, como o do TJPA) e o exceptions.py sem import do pacote: {extras}"
    )


def test_prova_um_modulo_com_imports_reprova():
    """Prova do gate: os schemas do TJPA (import mais leve que o client), no lugar das exceções, reprovariam."""
    assert "juscraper.schemas.cjsg" in _carregados_alem_dos_pacotes("juscraper.courts.tjpa.schemas")
