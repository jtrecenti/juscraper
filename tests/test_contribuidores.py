"""Seção Contribuidores do README: gate de sincronia e regras de ``scripts/gerar_contribuidores.py``.

O gate lê o ``git log`` do ``HEAD`` e precisa do histórico completo (``fetch-depth: 0``
no checkout dos workflows que rodam a suíte). Os demais testes usam repositórios
temporários; o git só roda neles.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from tests._tooling import carregar_script, git_saida

RAIZ = Path(__file__).resolve().parents[1]
GERADOR = RAIZ / "scripts" / "gerar_contribuidores.py"
contribuidores = carregar_script("gerar_contribuidores", GERADOR)
release = carregar_script("release", RAIZ / "scripts" / "release.py")
ISSUES = "https://github.com/jtrecenti/juscraper/issues"

DADOS = """mantenedores = ["mant"]
excluidos = ['\\[bot\\]', '<noreply@anthropic\\.com>']

[[contribuicoes]]
login = "antiga"
prs = [3]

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


@pytest.fixture
def repo(tmp_path):
    """Repositório com mantenedor, código, outras contribuições, coautor, bot e agente de IA."""
    git_saida(tmp_path, "init", "-q")
    git_saida(tmp_path, "config", "user.name", "Mant")
    git_saida(tmp_path, "config", "user.email", "1+mant@users.noreply.github.com")
    (tmp_path / "contribuidores.toml").write_text(DADOS, encoding="utf-8")
    (tmp_path / ".mailmap").write_text(MAILMAP, encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    (tmp_path / "README.md").write_text(
        f"# Projeto\n\n{contribuidores.INICIO}\n{contribuidores.FIM}\n\nFim.\n", encoding="utf-8",
    )
    git_saida(tmp_path, "add", ".")
    _commit(tmp_path, "Mant <1+mant@users.noreply.github.com>", "src/pacote.py")
    # Mesmo login em dois e-mails, um deles juntado pelo .mailmap: aparece uma vez, no nível Código.
    _commit(tmp_path, "Dois <dois@exemplo.org>", "docs/guia.md")
    _commit(tmp_path, "Dois <22+dois@users.noreply.github.com>", "src/outro.py")
    _commit(tmp_path, "Doc <33+doc@users.noreply.github.com>", "docs/outro.md")
    _commit(tmp_path, "dependabot[bot] <4+dependabot[bot]@users.noreply.github.com>", "src/dep.py")
    _commit(
        tmp_path, "Mant <1+mant@users.noreply.github.com>", "src/terceiro.py",
        "com coautores\n\nCo-authored-by: Coautora <55+coautora@users.noreply.github.com>\n"
        "Co-Authored-By: Claude <noreply@anthropic.com>\n",
    )
    # A relatora também tem commit fora de src/: fica em Outras contribuições, com o relato.
    _commit(tmp_path, "Relatora <66+relatora@users.noreply.github.com>", "notebooks/n.ipynb")
    return tmp_path


def _niveis(raiz: Path) -> dict[str, str]:
    _, pessoas = contribuidores.levantar(raiz)
    return {p.login: p.nivel for p in pessoas.values()}


def test_readme_do_repositorio_em_dia():
    """Gate: a seção do README é a que o script gera a partir do histórico e dos dados versionados."""
    raso = subprocess.run(
        ["git", "-C", str(RAIZ), "rev-parse", "--is-shallow-repository"],
        capture_output=True, encoding="utf-8", check=True,
    ).stdout.strip()
    assert raso == "false", "histórico raso: o checkout do CI precisa de fetch-depth: 0 (CONTRIBUTING.md)"
    atual = (RAIZ / "README.md").read_text(encoding="utf-8")
    esperado = contribuidores.substituir_bloco(atual, contribuidores.renderizar(*contribuidores.levantar(RAIZ)))
    assert atual == esperado, "README.md desatualizado: rode uv run python scripts/gerar_contribuidores.py"


def test_niveis_pelo_historico_changelog_e_dados(repo):
    assert _niveis(repo) == {
        "dois": "codigo",
        "coautora": "codigo",
        "doc": "outras",
        "relatora": "outras",
        "externa": "outras",
        "antiga": "outras",
        "vihumelo": "outras",
        "quem-relatou": "relatos",
    }


def test_renderiza_cada_pessoa_uma_vez_com_o_que_fez(repo):
    bloco = contribuidores.renderizar(*contribuidores.levantar(repo))

    assert bloco.startswith(contribuidores.INICIO)
    assert bloco.endswith(contribuidores.FIM)
    assert "**Mantenedores**: [`mant`](https://github.com/mant)." in bloco
    assert bloco.count("[`dois`]") == 1
    assert f"- [`relatora`](https://github.com/relatora): relato [#7]({ISSUES}/7)" in bloco
    assert (
        "- [`quem-relatou`](https://github.com/quem-relatou): relatos "
        f"[#41]({ISSUES}/41), [#42]({ISSUES}/42)"
    ) in bloco
    assert "- [`externa`](https://github.com/externa): PR [#40](https://github.com/jtrecenti/juscraper/pull/40)" in (
        bloco
    )
    assert "dependabot" not in bloco
    assert "Claude" not in bloco
    assert bloco.index("**Código**") < bloco.index("**Outras contribuições**") < bloco.index("**Relatos e ideias**")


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
    def rodar(*argumentos):
        return subprocess.run(
            [sys.executable, str(GERADOR), "--raiz", str(repo), *argumentos],
            capture_output=True, encoding="utf-8", check=False,
        )

    assert rodar("--check").returncode == 1
    assert rodar().stdout.strip() == "Atualizado: README.md"
    assert rodar("--check").returncode == 0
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
