"""Exercita a régua do Ruff e o gate das supressões em linha em repositórios temporários, sem rede."""

import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._helpers import trocar
from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[2]
GATE = carregar_script("check_lint_policy", RAIZ / "scripts/check_lint_policy.py")
_RUFF_BIN = shutil.which("ruff", path=str(Path(sys.executable).parent))
_CMD_RUFF = [_RUFF_BIN] if _RUFF_BIN else [sys.executable, "-m", "ruff"]


def executar_gate(raiz):
    try:
        erros = GATE.conferir(raiz)
    except (OSError, ValueError) as erro:
        return SimpleNamespace(returncode=1, stdout="", stderr=f"Política de lint inválida: {erro}\n")
    if erros:
        return SimpleNamespace(returncode=1, stdout="", stderr="\n".join(erros) + "\n")
    return SimpleNamespace(
        returncode=0,
        stdout=(
            "Política de lint válida: régua do Ruff só no pyproject.toml e sem dispensa nova, nenhuma dispensa de "
            "arquivo inteiro, todo # noqa de src/ na lista de exceções aceitas e toda supressão em linha com motivo.\n"
        ),
        stderr="",
    )


def executar_ruff(raiz, *argumentos):
    return subprocess.run(
        [*_CMD_RUFF, "check", "--no-cache", "--output-format", "concise", *argumentos],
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
    # Prova também a entrada CLI de ``scripts/check_lint_policy.py`` em processo separado.
    resultado = subprocess.run(
        [sys.executable, str(repositorio / "scripts/check_lint_policy.py")],
        cwd=repositorio, check=False, capture_output=True, encoding="utf-8",
    )
    assert resultado.returncode == 0, resultado.stderr
    assert "Política de lint válida" in resultado.stdout
    assert executar_ruff(repositorio, "src", "tests").returncode == 0


def aceitar_noqa(raiz, arquivo, codigo, criterio="exceção de teste"):
    entrada = f'[[aceito]]\narquivo = "{arquivo}"\ncodigo = "{codigo}"\ncriterio = "{criterio}"\n'
    caminho = raiz / "scripts/noqa_aceitos.toml"
    caminho.write_text(caminho.read_text(encoding="utf-8") + entrada, encoding="utf-8")


def gravar_modulo_novo(raiz, *linhas, caminho="src/novo.py"):
    corpo = "\n".join(linhas)
    (raiz / caminho).write_text(f'"""Módulo novo."""\n\n{corpo}\n', encoding="utf-8")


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


def test_noqa_aceito_sem_motivo_falha(repositorio):
    gravar_modulo_novo(repositorio, 'print("diagnóstico")  # noqa: T201')
    aceitar_noqa(repositorio, "src/novo.py", "T201")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert resultado.stderr.count("src/novo.py:3:") == 1
    assert "src/novo.py:3: noqa sem motivo" in resultado.stderr


def test_noqa_de_src_com_codigos_separados_por_espaco_confere_cada_um(repositorio):
    gravar_modulo_novo(repositorio, 'print("x")  # noqa: T201 ANN401 - motivo')
    aceitar_noqa(repositorio, "src/novo.py", "T201")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "# noqa: ANN401 fora da lista" in resultado.stderr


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


@pytest.mark.parametrize(("diretiva", "pasta"), [
    *((diretiva, "tests") for diretiva in (
        "# ruff: noqa: ARG001 - o arquivo todo", "# flake8: noqa", "# ruff: noqa",
        "# pylint: skip-file", "# mypy: ignore-errors", '# mypy: disable-error-code="arg-type"',
    )),
    ("# ruff: noqa", "src"),
    ("# ruff: noqa", "scripts"),
])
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


def gravar_teste(raiz, *linhas):
    gravar_modulo_novo(raiz, *linhas, caminho="tests/test_novo.py")


@pytest.mark.parametrize(("linha", "problema"), [
    ("x = 1  # noqa: ARG001", "noqa sem motivo"),
    ("x = 1  # type: ignore[arg-type]", "type: ignore sem motivo"),
    ("x = 1  # pylint: disable=protected-access", "pylint sem motivo"),
    ("x = 1  # nosec B105", "nosec sem motivo"),
    ("x = 1  # nosemgrep: regra-x", "nosemgrep sem motivo"),
    ("x = 1  # pragma: no cover", "pragma: no cover sem motivo"),
    # O mypy e o pylint leriam o texto depois do hífen como código.
    ("x = 1  # type: ignore[arg-type] - o motivo", "texto depois de type: ignore fora do formato"),
    ("x = 1  # pylint: disable=protected-access - o motivo", "texto depois de pylint fora do formato"),
    # O bandit e o Semgrep sem o código dispensam tudo na linha.
    ("x = 1  # nosec  # o motivo", "nosec sem o código"),
    ("x = 1  # nosemgrep  # o motivo", "nosemgrep sem o código"),
    # Um número não é motivo.
    ("x = 1  # noqa: ARG001 - 1", "noqa sem motivo"),
    ("x = 1  # nosec:  # o motivo", "nosec sem o código"),
])
def test_supressao_em_linha_sem_motivo_ou_fora_do_formato_falha(repositorio, linha, problema):
    gravar_teste(repositorio, linha)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert f"tests/test_novo.py:3: {problema}" in resultado.stderr


@pytest.mark.parametrize("linhas", [
    ("x = 1  # noqa: ARG001 - o motivo",),
    ("x = 1  # type: ignore[arg-type]  # o motivo",),
    ("x = 1  # pylint: disable=protected-access  # o motivo",),
    ("x = 1  # nosec B105  # o motivo",),
    ("x = 1  # nosemgrep: regra-x  # o motivo",),
    ("x = 1  # pragma: no cover - o motivo",),
    ("x = 1  # noqa: SLF001  # pylint: disable=protected-access  # o motivo vale para as duas",),
    ("x = 1  # noqa: ARG001 E501 - códigos separados por espaço, como o Ruff aceita",),
    ("x = 1  # nosec: B105  # o motivo",),
    ("# O motivo, num comentário sozinho logo acima.", "x = 1  # type: ignore[arg-type]"),
    # O noqa sem código é o PGH004 do Ruff, e não do gate.
    ("x = 1  # noqa",),
])
def test_supressao_em_linha_com_motivo_passa(repositorio, linhas):
    gravar_teste(repositorio, *linhas)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


@pytest.mark.parametrize("acima", [
    "# noqa: ARG001 - outra supressão não é motivo da linha de baixo",
    "y = 2  # o motivo de outra linha",
    "",
])
def test_so_comentario_de_texto_logo_acima_vale_como_motivo(repositorio, acima):
    gravar_teste(repositorio, acima, "x = 1  # type: ignore[arg-type]")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "tests/test_novo.py:4: type: ignore sem motivo" in resultado.stderr


def test_supressao_dentro_de_string_nao_conta(repositorio):
    gravar_teste(repositorio, 'x = "# type: ignore[arg-type]"')
    assert executar_gate(repositorio).returncode == 0


@pytest.mark.parametrize("linha", [
    'warnings.simplefilter("ignore")',
    'warnings.simplefilter("ignore", UserWarning)',
    'warnings.filterwarnings("ignore", category=UserWarning)',
    'warnings.filterwarnings("ignore", "", UserWarning)',
    'pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")',
    'pytestmark = pytest.mark.filterwarnings("ignore:.*:UserWarning")',
    # O mark aceita vários filtros; cada um conta.
    'pytestmark = pytest.mark.filterwarnings("ignore:.*dividida:UserWarning", "ignore::UserWarning")',
    'pytestmark = pytest.mark.filterwarnings("error", "ignore::UserWarning")',
    'warnings.simplefilter(action="ignore")',
    'warnings.filterwarnings(action="ignore")',
    'contexto = warnings.catch_warnings(action="ignore")',
    'config.addinivalue_line("filterwarnings", "ignore::UserWarning")',
])
def test_filtro_de_aviso_sem_mensagem_e_sem_motivo_falha(repositorio, linha):
    gravar_teste(repositorio, "import warnings", "", "import pytest", "", linha)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "tests/test_novo.py:7: filtro de aviso sem mensagem e sem motivo" in resultado.stderr


@pytest.mark.parametrize("linhas", [
    ('warnings.filterwarnings("ignore", ".*dividida", UserWarning)',),
    ('warnings.filterwarnings("ignore", message=".*dividida")',),
    ('pytestmark = pytest.mark.filterwarnings("ignore:.*dividida:UserWarning")',),
    ('warnings.simplefilter("ignore")  # o motivo',),
    ("# O motivo, logo acima.", 'warnings.simplefilter("ignore")'),
    ('warnings.simplefilter("error")',),
    ('pytestmark = pytest.mark.filterwarnings("error", "ignore:.*dividida:UserWarning")',),
    ('contexto = warnings.catch_warnings(record=True)',),
])
def test_filtro_de_aviso_com_mensagem_ou_motivo_passa(repositorio, linhas):
    gravar_teste(repositorio, "import warnings", "", "import pytest", "", *linhas)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_filtro_de_aviso_amplo_fora_de_tests_nao_e_conferido(repositorio):
    texto = 'import warnings\n\nwarnings.simplefilter("ignore")\n'
    (repositorio / "scripts/novo.py").write_text(texto, encoding="utf-8")
    assert executar_gate(repositorio).returncode == 0
