"""Seção Contribuidores do README: gate de sincronia e regras de ``scripts/gerar_contribuidores.py``.

O gate lê o ``git log`` do ``HEAD`` e precisa do histórico completo (``fetch-depth: 0``
no checkout dos workflows que rodam a suíte). Os demais testes usam repositórios
temporários; o git só roda neles.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests._tooling import carregar_script, executar_main, git_saida

RAIZ = Path(__file__).resolve().parents[1]
GERADOR = RAIZ / "scripts" / "gerar_contribuidores.py"
contribuidores = carregar_script("gerar_contribuidores", GERADOR)
release = carregar_script("release", RAIZ / "scripts" / "release.py")

DADOS = """mantenedores = ["mant"]
excluidos = ['\\[bot\\]', '<noreply@anthropic\\.com>']

[[relatos]]
login = "relatora"
issue = 7
pr = 8
"""
MAILMAP = "Pessoa Dois <22+dois@users.noreply.github.com> <dois@exemplo.org>\n"
CHANGELOG = """# Changelog

## [Unreleased]

### Fixed

- Corrige algo. Contribuição de @externa (#40)
- Corrige outra coisa. Relato de @quem-relatou (#41, #42)
- Ajuste interno. Relato de @mant (#43)

## [0.1.0] - 2026-01-01

- Antiga. Contribuição de vihumelo (#517)

[Unreleased]: https://github.com/jtrecenti/juscraper/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/jtrecenti/juscraper/releases/tag/v0.1.0
"""


def _commit(raiz: Path, autor: str, arquivo: str, mensagem: str = "mudança") -> None:
    caminho = raiz / arquivo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(caminho.read_text(encoding="utf-8") + "x\n" if caminho.exists() else "x\n", encoding="utf-8")
    git_saida(raiz, "add", arquivo)
    git_saida(raiz, "-c", "commit.gpgsign=false", "commit", "-q", "--author", autor, "-m", mensagem)


@pytest.fixture(scope="module")
def _repo_base(tmp_path_factory):
    """Repositório-modelo com mantenedor, contribuidores (autor, coautor), bot e agente de IA."""
    base = tmp_path_factory.mktemp("contribuidores_base")
    git_saida(base, "init", "-q")
    git_saida(base, "config", "user.name", "Mant")
    git_saida(base, "config", "user.email", "1+mant@users.noreply.github.com")
    (base / "contribuidores.toml").write_text(DADOS, encoding="utf-8")
    (base / ".mailmap").write_text(MAILMAP, encoding="utf-8")
    (base / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    (base / "README.md").write_text(
        f"# Projeto\n\n{contribuidores.INICIO}\n{contribuidores.FIM}\n\nFim.\n", encoding="utf-8",
    )
    git_saida(base, "add", ".")
    _commit(base, "Mant <1+mant@users.noreply.github.com>", "src/pacote.py")
    # Mesmo login em dois e-mails, um deles juntado pelo .mailmap: aparece uma vez.
    _commit(base, "Dois <dois@exemplo.org>", "docs/guia.md")
    _commit(base, "Dois <22+dois@users.noreply.github.com>", "src/outro.py")
    _commit(base, "Doc <33+doc@users.noreply.github.com>", "docs/outro.md")
    _commit(base, "dependabot[bot] <4+dependabot[bot]@users.noreply.github.com>", "src/dep.py")
    _commit(
        base, "Mant <1+mant@users.noreply.github.com>", "src/terceiro.py",
        "com coautores\n\nCo-authored-by: Coautora <55+coautora@users.noreply.github.com>\n"
        "Co-Authored-By: Claude <noreply@anthropic.com>\n",
    )
    # A relatora também tem commit: fica entre quem contribuiu, não no fim entre quem só relatou.
    _commit(base, "Relatora <66+relatora@users.noreply.github.com>", "notebooks/n.ipynb")
    return base


@pytest.fixture
def repo(tmp_path, _repo_base):
    destino = tmp_path / "repo"
    shutil.copytree(_repo_base, destino)
    return destino


def test_readme_do_repositorio_em_dia():
    """Gate: a seção do README é a que o script gera a partir do histórico e dos dados versionados.

    Com histórico raso, ``levantar`` levanta ``ValueError`` pedindo ``fetch-depth: 0``.
    """
    atual = (RAIZ / "README.md").read_text(encoding="utf-8")
    esperado = contribuidores.substituir_bloco(atual, contribuidores.renderizar(contribuidores.levantar(RAIZ)))
    assert atual == esperado, "README.md desatualizado: rode uv run python scripts/gerar_contribuidores.py"


def test_niveis_pelo_historico_changelog_e_dados(repo):
    """Mantenedor só no primeiro nível; no segundo, quem tem commit ou "Contribuição de", e no fim quem só relatou."""
    assert contribuidores.levantar(repo) == {
        "Mantenedores": ["mant"],
        "Contribuidores": ["coautora", "doc", "dois", "externa", "relatora", "vihumelo", "quem-relatou"],
    }


def test_renderiza_so_os_logins_de_cada_nivel():
    niveis = {"Mantenedores": ["mant"], "Contribuidores": ["b", "A-1"], "Vazio": []}

    assert contribuidores.renderizar(niveis) == (
        f"{contribuidores.INICIO}\n### Contribuidores\n\n"
        "**Mantenedores**: [`mant`](https://github.com/mant).\n\n"
        "**Contribuidores**: [`b`](https://github.com/b), [`A-1`](https://github.com/A-1).\n\n"
        f"{contribuidores.FIM}"
    )


def test_email_sem_login_pede_linha_no_mailmap(repo):
    _commit(repo, "Fulana <fulana@exemplo.org>", "src/novo.py")

    with pytest.raises(ValueError, match=r"Fulana <fulana@exemplo\.org>.*\.mailmap"):
        contribuidores.levantar(repo)


def test_historico_raso_e_recusado(repo, tmp_path_factory):
    raso = tmp_path_factory.mktemp("raso") / "clone"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", repo.as_uri(), str(raso)], check=True, capture_output=True,
    )

    with pytest.raises(ValueError, match="fetch-depth: 0"):
        contribuidores.levantar(raso)


def test_script_escreve_e_confere(repo):
    assert executar_main(contribuidores.main, GERADOR, "--raiz", str(repo), "--check").returncode == 1
    assert executar_main(contribuidores.main, GERADOR, "--raiz", str(repo)).stdout.strip() == "Atualizado: README.md"
    # Uma chamada em subprocesso prova a entrada CLI do script.
    check_cli = subprocess.run(
        [sys.executable, str(GERADOR), "--raiz", str(repo), "--check"],
        capture_output=True, encoding="utf-8", check=False,
    )
    assert check_cli.returncode == 0
    texto = (repo / "README.md").read_text(encoding="utf-8")
    assert texto.startswith("# Projeto\n\n")
    assert texto.endswith("\n\nFim.\n")


@pytest.mark.parametrize(
    "texto",
    [
        "sem marcadores",
        contribuidores.FIM + contribuidores.INICIO,
        contribuidores.INICIO * 2 + contribuidores.FIM,
    ],
    ids=["sem", "fora-de-ordem", "repetido"],
)
def test_marcadores_invalidos(texto):
    with pytest.raises(ValueError, match="único par"):
        contribuidores.substituir_bloco(texto, "bloco")


def test_agradecimentos_das_entradas_da_versao():
    corpo = CHANGELOG.split("## [0.1.0]", maxsplit=1)[0]

    assert contribuidores.agradecimentos(corpo, ["mant"]) == (
        "### Agradecimentos\n\n- @externa: contribuição (#40)\n- @quem-relatou: relato (#41, #42)\n"
    )
    assert contribuidores.agradecimentos("- Sem crédito.\n", ["mant"]) == ""


def test_release_fecha_a_versao_com_os_agradecimentos():
    agradecimentos = contribuidores.agradecimentos(release.corpo_unreleased(CHANGELOG), ["mant"])

    novo = release.promover_unreleased(CHANGELOG, "0.2.0", "2026-02-01", agradecimentos)

    assert "Relato de @mant (#43)\n\n### Agradecimentos\n\n- @externa: contribuição (#40)\n" in novo
    assert "- @quem-relatou: relato (#41, #42)\n\n## [0.1.0] - 2026-01-01\n" in novo
    introducao = CHANGELOG.split("## [Unreleased]", maxsplit=1)[0]
    assert novo.startswith(introducao + "## [Unreleased]\n\n## [0.2.0] - 2026-02-01\n")


def test_release_le_os_mantenedores_do_repositorio(repo, monkeypatch):
    monkeypatch.chdir(repo)

    novo = release.preparar_changelog("0.2.0")

    assert "### Agradecimentos\n\n- @externa: contribuição (#40)\n- @quem-relatou: relato (#41, #42)\n" in novo
    assert "@mant:" not in novo
