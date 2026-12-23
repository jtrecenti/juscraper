"""Exercita o gate de complexidade com Git, Lizard e Complexipy reais em repositórios temporários."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._tooling import carregar_script
from tests._tooling import git_saida as git

RAIZ = Path(__file__).resolve().parents[2]
GATE = carregar_script("check_complexity", RAIZ / "scripts/check_complexity.py")


def aninhada(nome, niveis, marca=""):
    """Função com ``niveis`` ``if`` encaixados: cognitiva 15, 21 e 28 para 5, 6 e 7 níveis."""
    linhas = [f"def {nome}(valores):{marca}"]
    recuo = "    "
    for nivel in range(niveis):
        linhas.append(f"{recuo}if valores[{nivel}]:")
        recuo += "    "
    linhas.extend([f"{recuo}return {niveis}", "    return 0"])
    return "\n".join(linhas) + "\n"


def em_cadeia(nome, termos):
    """Função plana com ``termos`` operandos de ``or``: ciclomática ``termos``, cognitiva 1."""
    return f"def {nome}(valores):\n    return " + " or ".join(f"valores[{i}]" for i in range(termos)) + "\n"


def gravar(raiz, *funcoes):
    (raiz / "src/modulo.py").write_text("\n\n".join(funcoes), encoding="utf-8")


def commitar(raiz):
    git(raiz, "add", ".")
    git(raiz, "-c", "user.name=Teste", "-c", "user.email=teste@example.com",
        "-c", "commit.gpgsign=false", "commit", "-qm", "Base de teste")


def executar_gate(raiz, *argumentos, python=sys.executable, ambiente=None):
    if argumentos or python != sys.executable or ambiente is not None:
        return subprocess.run(
            [python, str(raiz / "scripts/check_complexity.py"), *argumentos],
            cwd=raiz, check=False, capture_output=True, encoding="utf-8", env=ambiente,
        )
    try:
        erros = GATE.conferir(raiz)
    except subprocess.CalledProcessError as erro:
        return SimpleNamespace(
            returncode=1, stdout="",
            stderr=f"Falha ao listar os arquivos de {GATE.ALVO}/ no Git: {erro.stderr.decode().strip()}\n",
        )
    except FileNotFoundError as erro:
        return SimpleNamespace(returncode=1, stdout="", stderr=f"Gate de complexidade sem ferramenta: {erro}\n")
    if erros:
        return SimpleNamespace(
            returncode=1, stdout="", stderr=f"Complexidade acima de {GATE.TETO}:\n" + "\n".join(erros) + "\n",
        )
    return SimpleNamespace(
        returncode=0,
        stdout=f"Complexidade dentro da régua: ciclomática e cognitiva até {GATE.TETO} em {GATE.ALVO}/.\n",
        stderr="",
    )


def lizard_falso(diretorio, codigo_de_saida):
    """Módulo ``lizard`` que sai com o código dado sem imprimir aviso, à frente do real no PYTHONPATH."""
    diretorio.mkdir()
    (diretorio / "lizard.py").write_text(
        f'import sys\nsys.stderr.write("falha simulada\\n")\nsys.exit({codigo_de_saida})\n', encoding="utf-8",
    )
    return {**os.environ, "PYTHONPATH": str(diretorio)}


@pytest.fixture(scope="module")
def _repositorio_base(tmp_path_factory):
    base = tmp_path_factory.mktemp("complexity_repo_base")
    for diretorio in ("src", "scripts"):
        (base / diretorio).mkdir()
    shutil.copyfile(RAIZ / "scripts/check_complexity.py", base / "scripts/check_complexity.py")
    gravar(base, aninhada("simples", 2))
    git(base, "init", "-q")
    git(base, "config", "core.hooksPath", "/dev/null")
    commitar(base)
    return base


@pytest.fixture
def repositorio(tmp_path, _repositorio_base):
    destino = tmp_path / "repo"
    shutil.copytree(_repositorio_base, destino)
    return destino


def test_dentro_do_teto_passa(repositorio):
    # Prova também a entrada CLI de ``scripts/check_complexity.py`` em processo separado.
    resultado = subprocess.run(
        [sys.executable, str(repositorio / "scripts/check_complexity.py")],
        cwd=repositorio, check=False, capture_output=True, encoding="utf-8",
    )
    assert resultado.returncode == 0, resultado.stderr
    assert "Complexidade dentro da régua: ciclomática e cognitiva até 15 em src/." in resultado.stdout


def test_funcao_ja_commitada_acima_do_teto_falha(repositorio):
    gravar(repositorio, aninhada("antiga", 6), aninhada("simples", 2))
    commitar(repositorio)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert re.search(r"src/modulo\.py::antiga 21$", resultado.stderr, re.MULTILINE)
    assert "simples" not in resultado.stderr


def test_terminal_estreito_nao_troca_arquivo_e_funcao(repositorio):
    # Com COLUMNS estreito, o Complexipy quebraria o caminho e o FAILED em linhas próprias.
    gravar(repositorio, aninhada("antiga", 6))
    commitar(repositorio)
    resultado = executar_gate(repositorio, ambiente={**os.environ, "COLUMNS": "12"})
    assert resultado.returncode == 1
    assert re.search(r"src/modulo\.py::antiga 21$", resultado.stderr, re.MULTILINE)


def test_funcao_nova_acima_do_teto_falha(repositorio):
    gravar(repositorio, aninhada("simples", 2), aninhada("nova", 6))
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert re.search(r"src/modulo\.py::nova 21$", resultado.stderr, re.MULTILINE)


def test_funcao_no_teto_passa(repositorio):
    gravar(repositorio, aninhada("simples", 2), aninhada("nova", 5))
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_dispensa_por_comentario_nao_esconde_funcao_acima_do_teto(repositorio):
    gravar(repositorio, aninhada("simples", 2), aninhada("nova", 6, "  # noqa: complexipy"))
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "src/modulo.py::nova 21" in resultado.stderr


def test_ciclomatica_acima_do_teto_falha_mesmo_sem_mudanca(repositorio):
    gravar(repositorio, aninhada("simples", 2), em_cadeia("plana", 16))
    commitar(repositorio)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert re.search(r"plana has \d+ NLOC, 16 CCN", resultado.stderr)


def test_ciclomatica_no_teto_passa(repositorio):
    gravar(repositorio, aninhada("simples", 2), em_cadeia("plana", 15))
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_dispensa_do_lizard_por_comentario_falha(repositorio):
    perdoada = em_cadeia("plana", 16).replace("(valores):", "(valores):  # lizard forgives")
    gravar(repositorio, aninhada("simples", 2), perdoada)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "src/modulo.py:" in resultado.stderr
    assert "dispensa do Lizard proibida" in resultado.stderr


def test_dispensa_global_do_lizard_no_corpo_falha(repositorio):
    gravar(repositorio, "# lizard forgive global\n" + aninhada("simples", 2))
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "dispensa do Lizard proibida" in resultado.stderr


def test_lista_branca_do_lizard_nao_vale(repositorio):
    gravar(repositorio, aninhada("simples", 2), em_cadeia("plana", 16))
    (repositorio / "whitelizard.txt").write_text("plana\n", encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert re.search(r"plana has \d+ NLOC, 16 CCN", resultado.stderr)


def test_arquivo_nao_rastreado_fica_fora(repositorio):
    (repositorio / "src/rascunho.py").write_text(
        aninhada("rascunho", 6) + "\n\n" + em_cadeia("plana", 16), encoding="utf-8",
    )
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_arquivo_novo_no_indice_entra(repositorio):
    (repositorio / "src/rascunho.py").write_text(aninhada("rascunho", 6), encoding="utf-8")
    git(repositorio, "add", "src/rascunho.py")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert re.search(r"src/rascunho\.py::rascunho 21$", resultado.stderr, re.MULTILINE)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="No Windows, o python do venv ligado por symlink não acha o pyvenv.cfg e sai com 106 antes do gate.",
)
def test_complexipy_ausente_falha(repositorio, tmp_path_factory):
    # Um python acessado por outro caminho não acha o complexipy vizinho, e o PATH
    # restrito não o oferece; o Lizard falso deixa a falha vir só da ausência.
    binario = tmp_path_factory.mktemp("bin")
    (binario / "python").symlink_to(sys.executable)
    ambiente = lizard_falso(tmp_path_factory.mktemp("falso") / "pacote", 0)
    ambiente["PATH"] = os.pathsep.join([str(binario), "/usr/bin", "/bin"])
    resultado = executar_gate(repositorio, python=str(binario / "python"), ambiente=ambiente)
    assert resultado.returncode == 1
    assert "Gate de complexidade sem ferramenta" in resultado.stderr


def test_lizard_quebrado_sem_aviso_falha(repositorio, tmp_path_factory):
    ambiente = lizard_falso(tmp_path_factory.mktemp("falso") / "pacote", 2)
    resultado = executar_gate(repositorio, ambiente=ambiente)
    assert resultado.returncode == 1
    assert "falha simulada" in resultado.stderr


def test_fora_do_git_falha(repositorio):
    ambiente = {**os.environ, "GIT_DIR": str(repositorio / "sem-git")}
    resultado = executar_gate(repositorio, ambiente=ambiente)
    assert resultado.returncode == 1
    assert "Falha ao listar os arquivos de src/ no Git" in resultado.stderr


def test_workflow_roda_o_gate_sem_base():
    linhas = (RAIZ / ".github/workflows/quality.yml").read_text(encoding="utf-8").splitlines()
    chamadas = [linha.strip() for linha in linhas if "check_complexity.py" in linha]
    assert chamadas == ["run: uv run python scripts/check_complexity.py"]
    assert not [linha for linha in linhas if "COMPLEXITY_BASE" in linha]
    assert any(linha.strip() == "run: uv run pytest tests/complexity_gate -q" for linha in linhas)


def test_hook_do_pre_commit_roda_o_gate_em_src():
    texto = (RAIZ / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    blocos = re.findall(r"- id: complexity\n((?:\s{8}\S.*\n)+)", texto)
    assert len(blocos) == 1
    campos = dict(linha.strip().split(": ", 1) for linha in blocos[0].splitlines())
    assert campos["entry"] == "python scripts/check_complexity.py"
    assert campos["files"] == r"^src/.*\.py$"
    assert campos["pass_filenames"] == "false"
