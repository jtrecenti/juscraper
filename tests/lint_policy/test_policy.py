"""Exercita a régua do Ruff e o gate das supressões em linha em repositórios temporários, sem rede."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests._helpers import trocar

RAIZ = Path(__file__).resolve().parents[2]


def executar_gate(raiz):
    return subprocess.run(
        [sys.executable, str(raiz / "scripts/check_lint_policy.py")],
        cwd=raiz, check=False, capture_output=True, encoding="utf-8",
    )


def executar_ruff(raiz, *argumentos):
    return subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format", "concise", *argumentos],
        cwd=raiz, check=False, capture_output=True, encoding="utf-8",
    )


@pytest.fixture
def repositorio(tmp_path):
    for diretorio in ("src", "tests", "scripts"):
        (tmp_path / diretorio).mkdir()
    shutil.copyfile(RAIZ / "pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copyfile(RAIZ / "scripts/check_lint_policy.py", tmp_path / "scripts/check_lint_policy.py")
    (tmp_path / "scripts/noqa_aceitos.toml").write_text("", encoding="utf-8")
    (tmp_path / "tests/__init__.py").touch()
    return tmp_path


def test_repositorio_limpo_passa(repositorio):
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr
    assert "Política de lint válida" in resultado.stdout
    assert executar_ruff(repositorio, "src", "tests").returncode == 0


def aceitar_noqa(raiz, arquivo, codigo, criterio="exceção de teste"):
    entrada = f'[[aceito]]\narquivo = "{arquivo}"\ncodigo = "{codigo}"\ncriterio = "{criterio}"\n'
    caminho = raiz / "scripts/noqa_aceitos.toml"
    caminho.write_text(caminho.read_text(encoding="utf-8") + entrada, encoding="utf-8")


def gravar_modulo_novo(raiz, linha):
    (raiz / "src/novo.py").write_text(f'"""Módulo novo."""\n\n{linha}\n', encoding="utf-8")


@pytest.mark.parametrize(("linha", "codigo"), [
    ("VALOR = 1  # noqa: BLE001", "RUF100"),
    ("VALOR = 1  # noqa: FBT003", "RUF100"),
    ("VALOR = 1  # noqa: ERA001", "RUF100"),
    # pycodestyle e pyflakes são do Ruff: a supressão `noqa` deles também é conferida.
    ('VALOR = f"{1:02d}"  # noqa: E231', "RUF100"),
    ("VALOR = 1  # noqa: F401", "RUF100"),
    ('print("problema")  # noqa', "PGH004"),
])
def test_noqa_obsoleto_ou_sem_codigo_falha(repositorio, linha, codigo):
    gravar_modulo_novo(repositorio, linha)
    resultado = executar_ruff(repositorio, "src")
    assert resultado.returncode == 1
    # O Ruff imprime o caminho com a barra do sistema (``src\novo.py`` no Windows).
    linhas = resultado.stdout.replace("\\", "/").splitlines()
    assert any(linha.startswith("src/novo.py:3:") and f"[{codigo}]" in linha for linha in linhas)


@pytest.mark.parametrize("linha", [
    'print("diagnóstico")  # noqa: T201 - saída de diagnóstico',
    "import os  # noqa: F401 - reexporta o módulo",
])
def test_noqa_com_codigo_usado_passa(repositorio, linha):
    gravar_modulo_novo(repositorio, linha)
    codigo = linha.split("noqa: ")[1].split()[0]
    aceitar_noqa(repositorio, "src/novo.py", codigo)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr
    assert executar_ruff(repositorio, "src").returncode == 0


def test_noqa_redundante_com_a_politica_dos_testes_falha_no_ruff(repositorio):
    # O pyproject.toml já dispensa o S101 em tests/: a supressão em linha dele não silencia nada.
    (repositorio / "tests/test_novo.py").write_text(
        "def test_numero():\n    assert True  # noqa: S101 - assert de teste\n", encoding="utf-8",
    )
    resultado = executar_ruff(repositorio, "tests")
    assert resultado.returncode == 1
    assert "RUF100" in resultado.stdout


def test_politica_de_testes_dispensa_anotacao_docstring_e_assert(repositorio):
    (repositorio / "tests/test_novo.py").write_text('def test_numero():\n    assert True\n', encoding="utf-8")
    resultado = executar_ruff(repositorio, "tests")
    assert resultado.returncode == 0, resultado.stdout


def test_politica_de_src_continua_exigindo_anotacao_docstring_e_seguranca(repositorio):
    (repositorio / "src/novo.py").write_text('def obter():\n    assert True\n    return 1\n', encoding="utf-8")
    resultado = executar_ruff(repositorio, "src")
    assert resultado.returncode == 1
    for regra in ("ANN201", "D100", "D103", "S101"):
        assert regra in resultado.stdout


def test_docstring_existente_em_teste_continua_sujeita_ao_formato(repositorio):
    (repositorio / "tests/test_novo.py").write_text(
        'def test_numero():\n    """Sem ponto"""\n    assert True\n', encoding="utf-8",
    )
    resultado = executar_ruff(repositorio, "tests")
    assert resultado.returncode == 1
    assert "D415" in resultado.stdout


@pytest.mark.parametrize(("itens", "falha"), [
    ('"-p", "no:cacheprovider"\n    "tests/x.py::test_y"', True),
    ('"-p", "no:cacheprovider" "tests/x.py::test_y"', True),
    ('"-p", ("no:cacheprovider"\n    "tests/x.py::test_y")', False),
], ids=["virgula-em-duas-linhas", "virgula-na-mesma-linha", "entre-parenteses"])
def test_concatenacao_implicita_em_lista_falha_sem_conserto(repositorio, itens, falha):
    # O caso do #1173: a vírgula esquecida entre dois argumentos juntou os dois sem erro.
    arquivo = repositorio / "tests/test_novo.py"
    codigo = f"ARGUMENTOS = [\n    {itens},\n]\n"
    arquivo.write_text(codigo, encoding="utf-8")
    resultado = executar_ruff(repositorio, "--fix", "--unsafe-fixes", "tests/test_novo.py")
    assert resultado.returncode == falha, resultado.stdout
    assert ("ISC004" in resultado.stdout) == falha
    assert arquivo.read_text(encoding="utf-8") == codigo


def test_samples_ficam_fora_mesmo_quando_passados_explicitamente(repositorio):
    amostra = repositorio / "tests/tribunal/samples/invalido.py"
    amostra.parent.mkdir(parents=True)
    amostra.write_text("isto não é Python válido", encoding="utf-8")
    assert executar_ruff(repositorio, "src", "tests").returncode == 0
    assert executar_ruff(repositorio, str(amostra)).returncode == 0


def test_erro_de_sintaxe_nao_pode_passar_como_codigo_limpo(repositorio):
    (repositorio / "src/novo.py").write_text("def quebrado(\n", encoding="utf-8")
    resultado = executar_ruff(repositorio, "src")
    assert resultado.returncode == 1
    assert "invalid-syntax" in resultado.stdout


LINHA_COM_NOQA = 'print("diagnóstico")  # noqa: T201 - saída de diagnóstico'


def test_noqa_de_src_fora_da_lista_falha(repositorio):
    gravar_modulo_novo(repositorio, LINHA_COM_NOQA)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "src/novo.py:3: # noqa: T201 fora da lista de exceções aceitas" in resultado.stderr


def test_noqa_de_outro_arquivo_nao_herda_a_aceitacao(repositorio):
    aceitar_noqa(repositorio, "src/outro.py", "T201")
    gravar_modulo_novo(repositorio, LINHA_COM_NOQA)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "src/novo.py:3: # noqa: T201 fora da lista" in resultado.stderr
    assert "exceção obsoleta" in resultado.stderr


def test_noqa_aceito_sem_justificativa_na_linha_falha(repositorio):
    gravar_modulo_novo(repositorio, 'print("diagnóstico")  # noqa: T201')
    aceitar_noqa(repositorio, "src/novo.py", "T201")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "# noqa: T201 sem justificativa" in resultado.stderr


def test_noqa_de_varios_codigos_confere_cada_um(repositorio):
    gravar_modulo_novo(repositorio, 'print("x")  # noqa: T201, ANN401 - motivo')
    aceitar_noqa(repositorio, "src/novo.py", "T201")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "# noqa: ANN401 fora da lista" in resultado.stderr
    assert "# noqa: T201 fora da lista" not in resultado.stderr


def test_excecao_aceita_sem_noqa_no_arquivo_falha_como_obsoleta(repositorio):
    gravar_modulo_novo(repositorio, "VALOR = 1")
    aceitar_noqa(repositorio, "src/novo.py", "T201")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "remova a exceção obsoleta" in resultado.stderr
    assert "src/novo.py: T201" in resultado.stderr


def test_texto_noqa_em_string_nao_conta_como_comentario(repositorio):
    gravar_modulo_novo(repositorio, 'TEXTO = "# noqa: T201 - só um texto"')
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


@pytest.mark.parametrize("entrada", [
    '[[aceito]]\narquivo = "tests/x.py"\ncodigo = "T201"\ncriterio = "x"\n',
    '[[aceito]]\narquivo = "src/novo.py"\ncodigo = "T"\ncriterio = "x"\n',
    '[[aceito]]\narquivo = "src/novo.py"\ncodigo = "T201"\ncriterio = " "\n',
    '[[aceito]]\narquivo = "src/novo.py"\ncodigo = "T201"\n',
])
def test_lista_de_noqa_malformada_falha(repositorio, entrada):
    (repositorio / "scripts/noqa_aceitos.toml").write_text(entrada, encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "noqa_aceitos.toml" in resultado.stderr


@pytest.mark.parametrize("diretiva", ["# ruff: noqa: ARG001 - o arquivo todo", "# flake8: noqa", "# ruff: noqa"])
@pytest.mark.parametrize("pasta", ["src", "tests", "scripts"])
def test_dispensa_de_arquivo_inteiro_falha(repositorio, diretiva, pasta):
    (repositorio / pasta / "novo.py").write_text(f"{diretiva}\ndef obter(valor):\n    return 1\n", encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert f"{pasta}/novo.py:1: dispensa do arquivo inteiro proibida" in resultado.stderr


@pytest.mark.parametrize(("original", "alterado"), [
    ('"S607"]\n', '"S607"]\n"tests/x.py" = ["ARG001"]\n'),
    ('"PLR2004",\n]', '"PLR2004",\n    "ARG001",\n]'),
    ('[tool.ruff.lint.isort]', 'extend-ignore = ["ARG001"]\n\n[tool.ruff.lint.isort]'),
    ('"*.ipynb"]', '"*.ipynb", "tests/x.py"]'),
], ids=["per-file-ignores", "ignore", "extend-ignore", "extend-exclude"])
def test_dispensa_nova_na_regua_do_pyproject_falha(repositorio, original, alterado):
    arquivo = repositorio / "pyproject.toml"
    arquivo.write_text(trocar(arquivo.read_text(encoding="utf-8"), original, alterado), encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "difere da régua permanente" in resultado.stderr


@pytest.mark.parametrize("caminho", ["ruff.toml", "tests/ruff.toml", "tests/sub/.ruff.toml"])
def test_configuracao_do_ruff_fora_do_pyproject_falha(repositorio, caminho):
    arquivo = repositorio / caminho
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text('[lint]\nignore = ["ARG001"]\n', encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert f"{caminho}: configuração do Ruff fora do pyproject.toml da raiz" in resultado.stderr


def test_pyproject_aninhado_com_ruff_falha(repositorio):
    (repositorio / "tests/pyproject.toml").write_text('[tool.ruff.lint]\nignore = ["ARG001"]\n', encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "tests/pyproject.toml: configuração do Ruff fora" in resultado.stderr
