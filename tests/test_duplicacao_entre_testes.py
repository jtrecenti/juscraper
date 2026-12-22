"""Guarda contra o bloco de teste copiado entre arquivos do mesmo diretório de ``tests/``.

Dois arquivos do mesmo diretório com o mesmo bloco de :data:`LIMITE` linhas ou mais
(sem importações e sem docstrings) reprovam: o bloco vai para um módulo auxiliar
do diretório (``tests/<sigla>/_<nome>.py``) ou, se serve a mais de um diretório,
para ``tests/_helpers.py``. A regra e a lista de exceções estão em
``docs/_dev/testes.md`` > **Estado-alvo dos testes e definição de pronto**.

A detecção é a do pylint (``pylint.checkers.symilar``), a mesma de ``symilar``,
rodada por diretório: o que se repete entre diretórios diferentes não conta aqui.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pylint.checkers.symilar import Symilar  # type: ignore[import-not-found,unused-ignore]

TESTES = Path(__file__).resolve().parent
LIMITE = 10

#: ``{"<diretório>": {"<arquivo>": "<motivo>"}}``: arquivos que podem dividir bloco com outro do diretório.
#: O motivo diz por que não vale extrair, ou onde a extração está planejada.
EXCECOES: dict[str, dict[str, str]] = {}


def _diretorios() -> list[Path]:
    return [TESTES, *sorted(p for p in TESTES.iterdir() if p.is_dir() and p.name != "__pycache__")]


def _chave(diretorio: Path) -> str:
    return "." if diretorio == TESTES else diretorio.name


def _blocos(diretorio: Path, *, com_excecoes: bool = True) -> list[str]:
    """Cada bloco repetido entre os arquivos de ``diretorio``, sem os que só envolvem arquivos isentos."""
    arquivos = sorted(diretorio.glob("*.py"))
    if len(arquivos) < 2:
        return []
    isentos = EXCECOES.get(_chave(diretorio), {}) if com_excecoes else {}
    symilar = Symilar(min_lines=LIMITE, ignore_comments=True, ignore_docstrings=True, ignore_imports=True)
    for arquivo in arquivos:
        with arquivo.open(encoding="utf-8") as aberto:
            symilar.append_stream(arquivo.name, aberto)
    achados = []
    for _, pontas in symilar._compute_sims():  # noqa: SLF001 (o pylint só expõe o cálculo por essa API)
        locais = sorted((lineset.name, inicio) for lineset, inicio, _ in pontas)
        if all(nome in isentos for nome, _ in locais):
            continue
        achados.append(f"tests/{diretorio.name}: " + " e ".join(f"{nome}:{inicio}" for nome, inicio in locais))
    return achados


@pytest.mark.parametrize("diretorio", _diretorios(), ids=lambda d: d.name)
def test_diretorio_sem_bloco_repetido_entre_arquivos(diretorio: Path) -> None:
    assert _blocos(diretorio) == [], (
        f"bloco de {LIMITE}+ linhas repetido entre arquivos de tests/{diretorio.name}: "
        "mova para tests/<sigla>/_<nome>.py (ou tests/_helpers.py se serve a mais de um diretório)"
    )


def test_excecoes_ainda_valem() -> None:
    """Exceção cujo arquivo já não divide bloco com outro sai da lista."""
    obsoletas = []
    for chave, arquivos in EXCECOES.items():
        achados = _blocos(TESTES if chave == "." else TESTES / chave, com_excecoes=False)
        obsoletas += [f"{chave}/{arq}" for arq in arquivos if not any(arq in achado for achado in achados)]
    assert obsoletas == []
