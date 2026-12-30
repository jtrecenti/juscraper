"""O ambiente Git da suíte: não grava no repositório das variáveis ``GIT_*`` nem deixa manutenção em segundo plano."""
import os
import subprocess
import sys
from pathlib import Path

from tests._tooling import git_saida

RAIZ = Path(__file__).resolve().parents[1]


def test_gates_nao_gravam_no_repositorio_do_ambiente(tmp_path):
    """Como dentro de um hook do git: ``GIT_DIR`` aponta para outro repositório."""
    alheio = tmp_path / "alheio.git"
    subprocess.run(["git", "init", "-q", "--bare", str(alheio)], check=True)
    ambiente = {**os.environ, "GIT_DIR": str(alheio), "GIT_INDEX_FILE": str(tmp_path / "index")}

    resultado = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
         "tests/complexity_gate/test_gate.py::test_arquivo_novo_no_indice_entra"],
        cwd=RAIZ, env=ambiente, capture_output=True, encoding="utf-8", check=False,
    )

    assert resultado.returncode == 0, resultado.stdout + resultado.stderr

    def git_alheio(*argumentos):
        return subprocess.run(
            ["git", "--git-dir", str(alheio), *argumentos], capture_output=True, encoding="utf-8", check=False,
        ).stdout

    assert git_alheio("for-each-ref") == ""
    assert git_alheio("config", "--get", "core.hooksPath") == ""


def test_commit_nao_dispara_manutencao_em_segundo_plano(tmp_path, monkeypatch):
    """A manutenção solta do commit apagava ``maintenance.lock`` no meio do ``copytree`` do repositório-modelo."""
    rastro = tmp_path / "rastro"
    git_saida(tmp_path, "init", "-q")
    monkeypatch.setenv("GIT_TRACE", str(rastro))

    git_saida(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
              "-c", "core.hooksPath=/dev/null", "commit", "-q", "--allow-empty", "-m", "vazio")

    comandos = rastro.read_text(encoding="utf-8")
    assert "commit" in comandos
    assert "maintenance" not in comandos
