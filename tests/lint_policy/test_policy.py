"""Exercita o gate com Git e Ruff reais em repositórios temporários, sem rede."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests._helpers import trocar_todas
from tests._tooling import git_saida as git

RAIZ = Path(__file__).resolve().parents[2]
# Só ``tests/`` tem dispensa temporária: o exemplo é um helper de teste com argumento sem uso (ARG001).
CODIGO_ANTIGO = "def obter_numero(valor):\n    return 1\n"
CODIGO_CORRIGIDO = CODIGO_ANTIGO.replace("obter_numero(valor):", "obter_numero():")
# Em src/, o exemplo de dívida é a anotação de retorno (ANN201), que os testes dispensam de vez.
MODULO_SEM_ANOTACAO = '"""Módulo."""\n\n\ndef obter():\n    """Retorna."""\n    return 1\n'


def gravar_excecoes(raiz, excecoes):
    linhas = ['extend = "pyproject.toml"', "[lint.extend-per-file-ignores]"]
    linhas.extend(f"{json.dumps(caminho)} = {json.dumps(regras)}" for caminho, regras in excecoes.items())
    (raiz / "ruff.toml").write_text("\n".join(linhas) + "\n", encoding="utf-8")


def executar_gate(raiz, *argumentos):
    return subprocess.run(
        [sys.executable, str(raiz / "scripts/check_lint_policy.py"), *argumentos],
        cwd=raiz, check=False, capture_output=True, encoding="utf-8",
    )


def executar_ruff(raiz, *argumentos):
    return subprocess.run(
        [sys.executable, "-m", "ruff", "check", *argumentos],
        cwd=raiz, check=False, capture_output=True, encoding="utf-8",
    )


def registrar_base(raiz):
    git(raiz, "add", ".")
    git(raiz, "-c", "user.name=Teste", "-c", "user.email=teste@example.com",
        "-c", "commit.gpgsign=false", "commit", "-qm", "Base de teste")
    git(raiz, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.fixture
def repositorio(tmp_path):
    for diretorio in ("src", "tests", "scripts"):
        (tmp_path / diretorio).mkdir()
    shutil.copyfile(RAIZ / "pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copyfile(RAIZ / "scripts/check_lint_policy.py", tmp_path / "scripts/check_lint_policy.py")
    (tmp_path / "scripts/noqa_aceitos.toml").write_text("", encoding="utf-8")
    (tmp_path / "tests/antigo.py").write_text(CODIGO_ANTIGO, encoding="utf-8")
    (tmp_path / "tests/__init__.py").touch()
    gravar_excecoes(tmp_path, {"tests/antigo.py": ["ARG001"]})
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "core.hooksPath", "/dev/null")
    registrar_base(tmp_path)
    return tmp_path


def test_codigo_antigo_passa_com_a_dispensa_existente(repositorio):
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr
    assert "nenhuma dispensa nova ou obsoleta" in resultado.stdout
    assert executar_ruff(repositorio, "src", "tests").returncode == 0


def test_correcao_com_remocao_da_dispensa_passa(repositorio):
    (repositorio / "tests/antigo.py").write_text(CODIGO_CORRIGIDO, encoding="utf-8")
    gravar_excecoes(repositorio, {})
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_correcao_exige_retirar_dispensa_obsoleta(repositorio):
    (repositorio / "tests/antigo.py").write_text(CODIGO_CORRIGIDO, encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Remova a dispensa obsoleta: tests/antigo.py: ARG001" in resultado.stderr


def test_arquivo_excluido_exige_retirar_dispensa(repositorio):
    (repositorio / "tests/antigo.py").unlink()
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "dispensa obsoleta: tests/antigo.py: ARG001" in resultado.stderr


def test_nova_ocorrencia_da_regra_dispensada_no_mesmo_arquivo_passa(repositorio):
    caminho = repositorio / "tests/antigo.py"
    caminho.write_text(CODIGO_ANTIGO + '\n\ndef outro_numero(extra):\n    return 2\n', encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_arquivo_novo_nao_herda_dispensa(repositorio):
    (repositorio / "tests/novo.py").write_text(CODIGO_ANTIGO, encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "tests/novo.py:1: ARG001" in resultado.stderr
    assert executar_ruff(repositorio, "src", "tests").returncode == 1


def test_regra_diferente_no_arquivo_antigo_falha(repositorio):
    (repositorio / "tests/antigo.py").write_text(CODIGO_ANTIGO + '\nprint("novo problema")\n', encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "T201" in resultado.stderr


def test_nao_permite_acrescentar_regra_a_arquivo_dispensado(repositorio):
    (repositorio / "tests/antigo.py").write_text(CODIGO_ANTIGO + '\nprint("problema")\n', encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001", "T201"]})
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Nova dispensa proibida: tests/antigo.py: T201" in resultado.stderr


def test_nao_permite_trocar_dispensa_entre_arquivos(repositorio):
    (repositorio / "tests/antigo.py").write_text(CODIGO_CORRIGIDO, encoding="utf-8")
    (repositorio / "tests/novo.py").write_text(CODIGO_ANTIGO, encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/novo.py": ["ARG001"]})
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Nova dispensa proibida: tests/novo.py: ARG001" in resultado.stderr


def test_base_inexistente_falha_sem_ignorar_comparacao(repositorio):
    resultado = executar_gate(repositorio, "--base-ref", "referencia-inexistente")
    assert resultado.returncode == 1
    assert "Falha ao consultar a base Git" in resultado.stderr


def test_dispensa_retirada_da_base_nao_pode_voltar(repositorio):
    (repositorio / "tests/antigo.py").write_text(CODIGO_CORRIGIDO, encoding="utf-8")
    gravar_excecoes(repositorio, {})
    registrar_base(repositorio)
    (repositorio / "tests/antigo.py").write_text(CODIGO_ANTIGO, encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001"]})
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Nova dispensa proibida: tests/antigo.py: ARG001" in resultado.stderr


def test_comparacao_usa_ancestral_comum_quando_main_avanca(repositorio):
    origem = git(repositorio, "rev-parse", "HEAD")
    (repositorio / "tests/antigo.py").write_text(CODIGO_CORRIGIDO, encoding="utf-8")
    gravar_excecoes(repositorio, {})
    registrar_base(repositorio)
    git(repositorio, "checkout", "--detach", origem)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_base_congelada_do_pr_acusa_dispensa_que_a_main_ganhou_depois(repositorio):
    abertura_do_pr = git(repositorio, "rev-parse", "HEAD")
    (repositorio / "tests/outro.py").write_text(CODIGO_ANTIGO, encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001"], "tests/outro.py": ["ARG001"]})
    registrar_base(repositorio)
    congelada = executar_gate(repositorio, "--base-ref", abertura_do_pr)
    assert congelada.returncode == 1
    assert "Nova dispensa proibida: tests/outro.py: ARG001" in congelada.stderr
    ponta = executar_gate(repositorio)
    assert ponta.returncode == 0, ponta.stderr


def test_workflow_compara_o_pr_com_a_ponta_da_branch_de_destino():
    linhas = (RAIZ / ".github/workflows/lint.yml").read_text(encoding="utf-8").splitlines()
    bases = [linha.split(":", 1)[1].strip() for linha in linhas if linha.strip().startswith("LINT_BASE:")]
    assert bases == [
        "${{ github.event_name == 'pull_request' && format('origin/{0}', github.base_ref) || github.event.before }}",
    ]
    # A variável só protege se toda chamada do gate a usar como base.
    chamadas = [linha.strip() for linha in linhas if "check_lint_policy.py" in linha]
    assert chamadas
    assert all(chamada.endswith('check_lint_policy.py --base-ref "$LINT_BASE"') for chamada in chamadas)


def test_referencia_explicita_funciona_sem_origin_main(repositorio):
    origem = git(repositorio, "rev-parse", "HEAD")
    git(repositorio, "update-ref", "-d", "refs/remotes/origin/main")
    resultado = executar_gate(repositorio, "--base-ref", origem)
    assert resultado.returncode == 0, resultado.stderr


@pytest.mark.parametrize("excecoes", [
    {"tests/*.py": ["ARG001"]},
    {"tests/antigo.py": ["ARG"]},
    {"tests/../tests/antigo.py": ["ARG001"]},
    {"tests/antigo.py": ["ARG001", "ARG001"]},
    {"tests/antigo.py": []},
    {"scripts/antigo.py": ["ARG001"]},
])
def test_rejeita_dispensa_ampla_ou_malformada(repositorio, excecoes):
    gravar_excecoes(repositorio, excecoes)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Política de lint inválida" in resultado.stderr


@pytest.mark.parametrize("na_base", [False, True])
def test_src_nao_aceita_dispensa_nova_nem_herdada_da_base(repositorio, na_base):
    (repositorio / "src/antigo.py").write_text(MODULO_SEM_ANOTACAO, encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001"], "src/antigo.py": ["ANN201"]})
    if na_base:
        registrar_base(repositorio)
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "src/ não tem dispensa no ruff.toml" in resultado.stderr
    assert "# noqa: CÓDIGO - justificativa" in resultado.stderr
    assert "Nova dispensa proibida" not in resultado.stderr


def test_base_com_dispensa_de_src_aceita_a_retirada(repositorio):
    # Branch aberta antes do fim das dispensas de src/: a base ainda as lista, e retirá-las passa.
    (repositorio / "src/antigo.py").write_text(MODULO_SEM_ANOTACAO, encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001"], "src/antigo.py": ["ANN201"]})
    registrar_base(repositorio)
    anotado = MODULO_SEM_ANOTACAO.replace("obter():", "obter() -> int:")
    (repositorio / "src/antigo.py").write_text(anotado, encoding="utf-8")
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001"]})
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_rejeita_configuracao_extra_no_arquivo_de_dispensas(repositorio):
    with (repositorio / "ruff.toml").open("a", encoding="utf-8") as arquivo:
        arquivo.write('\n[lint]\nignore = ["T201"]\n')
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Política de lint inválida" in resultado.stderr


@pytest.mark.parametrize(("original", "alterado"), [
    ("[lint.extend-per-file-ignores]", 'extend-exclude = ["src"]\n[lint.extend-per-file-ignores]'),
    ('extend = "pyproject.toml"', 'extend = "outro.toml"'),
])
def test_rejeita_topo_alterado_no_arquivo_de_dispensas(repositorio, original, alterado):
    arquivo = repositorio / "ruff.toml"
    texto = arquivo.read_text(encoding="utf-8")
    arquivo.write_text(trocar_todas(texto, original, alterado), encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "Política de lint inválida" in resultado.stderr


def test_base_sem_ruff_toml_falha_com_orientacao(repositorio):
    # Base anterior à adoção da régua: referência desatualizada ou branch que não integrou a main.
    (repositorio / "ruff.toml").unlink()
    registrar_base(repositorio)
    gravar_excecoes(repositorio, {"tests/antigo.py": ["ARG001"]})
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "não tem ruff.toml" in resultado.stderr
    assert "git fetch" in resultado.stderr
    assert "merge ou rebase" in resultado.stderr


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
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert f"src/novo.py:3: {codigo}" in resultado.stderr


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


def test_noqa_redundante_com_dispensa_do_arquivo_falha_no_ruff(repositorio):
    # Enquanto ruff.toml dispensa a regra no arquivo, a supressão em linha dela não silencia nada.
    caminho = repositorio / "tests/antigo.py"
    caminho.write_text(CODIGO_ANTIGO.replace("(valor):", "(valor):  # noqa: ARG001"), encoding="utf-8")
    resultado = executar_ruff(repositorio, "--config", "ruff.toml", "src", "tests")
    assert resultado.returncode == 1
    assert "RUF100" in resultado.stdout


def test_politica_de_testes_dispensa_anotacao_docstring_e_assert(repositorio):
    (repositorio / "tests/test_novo.py").write_text('def test_numero():\n    assert True\n', encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr


def test_politica_de_src_continua_exigindo_anotacao_docstring_e_seguranca(repositorio):
    (repositorio / "src/novo.py").write_text('def obter():\n    assert True\n    return 1\n', encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    for regra in ("ANN201", "D100", "D103", "S101"):
        assert regra in resultado.stderr


def test_docstring_existente_em_teste_continua_sujeita_ao_formato(repositorio):
    (repositorio / "tests/test_novo.py").write_text(
        'def test_numero():\n    """Sem ponto"""\n    assert True\n', encoding="utf-8",
    )
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "D415" in resultado.stderr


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
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 0, resultado.stderr
    assert executar_ruff(repositorio, str(amostra)).returncode == 0


def test_erro_de_sintaxe_nao_pode_passar_como_codigo_limpo(repositorio):
    (repositorio / "src/novo.py").write_text("def quebrado(\n", encoding="utf-8")
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "invalid-syntax" in resultado.stderr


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
    resultado = executar_gate(repositorio, "--base-ref", "origin/main")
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


def test_diretiva_de_arquivo_inteiro_tambem_precisa_estar_na_lista(repositorio):
    gravar_modulo_novo(repositorio, '# ruff: noqa: T201 - o arquivo todo\nprint("x")')
    resultado = executar_gate(repositorio)
    assert resultado.returncode == 1
    assert "# noqa: T201 fora da lista" in resultado.stderr
