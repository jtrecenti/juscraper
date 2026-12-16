"""Gera a seção Contribuidores do README a partir do git log, do CHANGELOG e de contribuidores.toml, sem rede.

Cada pessoa aparece uma vez, no nível mais alto que alcança (critérios em
CONTRIBUTING.md > Contribuidores):

- Mantenedores: os logins de ``mantenedores`` em ``contribuidores.toml``;
- Código: autor ou coautor (trailer ``Co-authored-by``) de commit que muda ``src/``;
- Outras contribuições: autor ou coautor de commit que não muda ``src/``, ou
  creditado por "Contribuição de @x (#PR)" no CHANGELOG;
- Relatos e ideias: "Relato de @x (#issue)" no CHANGELOG ou relato anterior à
  regra em ``contribuidores.toml``.

O histórico é o do ``HEAD``: na ``main``, o da ``main``; num PR, o da ``main``
com os commits do PR, de modo que quem contribui pela primeira vez se inclui
no próprio PR. O login vem do e-mail canônico do ``.mailmap`` (o noreply do
GitHub); autor ou coautor sem esse e-mail, fora dos excluídos, é erro.
"""

import argparse
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

RAIZ = Path(__file__).resolve().parents[1]
INICIO = "<!-- contribuidores:inicio -->"
FIM = "<!-- contribuidores:fim -->"
REPOSITORIO = "https://github.com/jtrecenti/juscraper"
LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
NOREPLY = re.compile(rf"^(?:\d+\+)?({LOGIN})@users\.noreply\.github\.com$", re.IGNORECASE)
IDENTIDADE = re.compile(r"^\s*(.*?)\s*<([^<>\s]+)>\s*$")
# "Contribuição de @x (#517)" e "Relato de @x (#713, #714)"; o @ é opcional (entradas antigas não o têm).
MENCAO = re.compile(rf"\b(Contribuição|Relato) de @?({LOGIN}) \((#\d+(?:, #\d+)*)\)")
NIVEIS = {
    "codigo": ("Código", "commits na `main` que mudam `src/`"),
    "outras": ("Outras contribuições", "documentação, notebooks, testes, build e CI"),
    "relatos": ("Relatos e ideias", "issues que levaram a uma mudança no pacote ou na documentação"),
}


class Modelo(BaseModel):
    """Rejeita campos desconhecidos no arquivo de dados."""

    model_config = ConfigDict(extra="forbid")


class ContribuicaoAntiga(Modelo):
    """PRs de uma pessoa anteriores à regra do CHANGELOG."""

    login: str = Field(pattern=f"^{LOGIN}$")
    prs: list[int] = Field(min_length=1)


class RelatoAntigo(Modelo):
    """Issue anterior à regra do CHANGELOG e o PR que a resolveu."""

    login: str = Field(pattern=f"^{LOGIN}$")
    issue: int
    pr: int


class Dados(Modelo):
    """Conteúdo de ``contribuidores.toml``."""

    mantenedores: list[str] = Field(min_length=1)
    excluidos: list[str] = Field(default_factory=list)
    contribuicoes: list[ContribuicaoAntiga] = Field(default_factory=list)
    relatos: list[RelatoAntigo] = Field(default_factory=list)


@dataclass
class Pessoa:
    """O que uma pessoa fez, para escolher o nível e montar a linha."""

    login: str
    codigo: bool = False
    commits: bool = False
    prs: set[int] = field(default_factory=set)
    issues: set[int] = field(default_factory=set)

    @property
    def nivel(self) -> str:
        """Nível mais alto que a pessoa alcança."""
        if self.codigo:
            return "codigo"
        if self.commits or self.prs:
            return "outras"
        return "relatos"


def _git(raiz: Path, *argumentos: str) -> str:
    """Saída do git no repositório ``raiz``."""
    resultado = subprocess.run(
        ["git", "-C", str(raiz), "-c", "core.quotePath=false", *argumentos],
        capture_output=True, encoding="utf-8", check=False,
    )
    if resultado.returncode != 0:
        raise ValueError(f"git {' '.join(argumentos)} falhou: {resultado.stderr.strip()}")
    return resultado.stdout


def ler_dados(raiz: Path) -> Dados:
    """Lê e valida ``contribuidores.toml``."""
    with (raiz / "contribuidores.toml").open("rb") as arquivo:
        return Dados.model_validate(tomllib.load(arquivo))


def commits(raiz: Path) -> list[tuple[list[str], bool]]:
    """Cada commit do ``HEAD`` sem os de merge: as identidades (autor e coautores) e se muda ``src/``.

    Levanta ``ValueError`` com histórico raso, em que faltariam autores.
    """
    if _git(raiz, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise ValueError(
            "Histórico raso: o git log não vê todos os autores. No CI, use fetch-depth: 0 no "
            "actions/checkout; localmente, git fetch --unshallow."
        )
    saida = _git(
        raiz, "log", "--no-merges", "--name-only",
        "--format=%x1e%an <%ae>%x1f%(trailers:key=Co-authored-by,valueonly,separator=%x1f)", "HEAD",
    )
    resultado = []
    for registro in saida.split("\x1e")[1:]:
        cabecalho, _, arquivos = registro.partition("\n")
        identidades = [parte for parte in cabecalho.split("\x1f") if parte.strip()]
        muda_src = any(linha.startswith("src/") for linha in arquivos.splitlines())
        resultado.append((identidades, muda_src))
    return resultado


def canonicas(raiz: Path, identidades: Iterable[str]) -> dict[str, str]:
    """"Nome <e-mail>" de cada identidade com o ``.mailmap`` aplicado, pelo próprio git."""
    unicas = sorted({i for i in identidades if IDENTIDADE.match(i)})
    if not unicas:
        return {}
    mapeadas = _git(raiz, "check-mailmap", *unicas).splitlines()
    return dict(zip(unicas, mapeadas, strict=True))


def mencoes(texto: str) -> list[tuple[str, str, list[int]]]:
    """Menções do CHANGELOG: ``("Contribuição" | "Relato", login, números)``, na ordem do texto."""
    return [
        (tipo, login, [int(n) for n in re.findall(r"\d+", numeros)])
        for tipo, login, numeros in MENCAO.findall(texto)
    ]


def levantar(raiz: Path) -> tuple[Dados, dict[str, Pessoa]]:
    """Junta git, CHANGELOG e dados numa pessoa por login (chave em minúsculas), sem mantenedores."""
    dados = ler_dados(raiz)
    excluidos = [re.compile(padrao, re.IGNORECASE) for padrao in dados.excluidos]
    mantenedores = {login.casefold() for login in dados.mantenedores}
    pessoas: dict[str, Pessoa] = {}

    def pessoa(login: str) -> Pessoa | None:
        if login.casefold() in mantenedores:
            return None
        return pessoas.setdefault(login.casefold(), Pessoa(login))

    historico = commits(raiz)
    mapa = canonicas(raiz, (i for identidades, _ in historico for i in identidades))
    sem_login = set()
    for identidades, muda_src in historico:
        for identidade in identidades:
            canonica = mapa.get(identidade)
            if canonica is None or any(padrao.search(canonica) for padrao in excluidos):
                continue
            email = IDENTIDADE.match(canonica).group(2)  # type: ignore[union-attr]
            achado = NOREPLY.match(email)
            if achado is None:
                sem_login.add(canonica)
                continue
            if (alvo := pessoa(achado.group(1))) is not None:
                alvo.commits = True
                alvo.codigo = alvo.codigo or muda_src
    if sem_login:
        raise ValueError(
            "Sem login do GitHub para " + ", ".join(sorted(sem_login)) + ". Acrescente ao .mailmap a linha "
            "'Nome <ID+login@users.noreply.github.com> <e-mail do commit>' (CONTRIBUTING.md > Contribuidores)."
        )
    for tipo, login, numeros in mencoes((raiz / "CHANGELOG.md").read_text(encoding="utf-8")):
        if (alvo := pessoa(login)) is not None:
            (alvo.prs if tipo == "Contribuição" else alvo.issues).update(numeros)
    for contribuicao in dados.contribuicoes:
        if (alvo := pessoa(contribuicao.login)) is not None:
            alvo.prs.update(contribuicao.prs)
    for relato in dados.relatos:
        if (alvo := pessoa(relato.login)) is not None:
            alvo.issues.add(relato.issue)
    return dados, pessoas


def _perfil(login: str) -> str:
    return f"[`{login}`](https://github.com/{login})"


def _numeros(rotulo: str, caminho: str, numeros: set[int]) -> str:
    links = ", ".join(f"[#{n}]({REPOSITORIO}/{caminho}/{n})" for n in sorted(numeros))
    return f"{rotulo}{'s' if len(numeros) > 1 else ''} {links}"


def renderizar(dados: Dados, pessoas: dict[str, Pessoa]) -> str:
    """O bloco do README entre os marcadores, com os marcadores."""
    linhas = [
        INICIO, "### Contribuidores", "",
        "Lista gerada por `scripts/gerar_contribuidores.py` a partir do histórico da `main`, do CHANGELOG e de "
        "`contribuidores.toml` ([critérios](https://github.com/jtrecenti/juscraper/blob/main/CONTRIBUTING.md"
        "#contribuidores)). Cada pessoa aparece uma vez, no nível mais alto que alcança.", "",
        "**Mantenedores**: " + ", ".join(_perfil(login) for login in dados.mantenedores) + ".", "",
    ]
    for chave, (titulo, descricao) in NIVEIS.items():
        nivel = sorted((p for p in pessoas.values() if p.nivel == chave), key=lambda p: p.login.casefold())
        if not nivel:
            continue
        linhas.extend([f"**{titulo}** ({descricao}):", ""])
        for p in nivel:
            feitos = [_numeros("PR", "pull", p.prs)] if p.prs else []
            if p.issues:
                feitos.append(_numeros("relato", "issues", p.issues))
            linhas.append(f"- {_perfil(p.login)}" + (f": {'; '.join(feitos)}" if feitos else ""))
        linhas.append("")
    linhas.append(FIM)
    return "\n".join(linhas)


def substituir_bloco(texto: str, bloco: str) -> str:
    """Troca o bloco entre o par único de marcadores, preservando o resto do documento."""
    if texto.count(INICIO) != 1 or texto.count(FIM) != 1 or texto.index(INICIO) > texto.index(FIM):
        raise ValueError("README.md deve conter um único par de marcadores de contribuidores, em ordem.")
    antes, resto = texto.split(INICIO)
    return antes + bloco + resto.split(FIM)[1]


def agradecimentos(corpo: str, mantenedores: Iterable[str]) -> str:
    """Subseção ``### Agradecimentos`` das pessoas creditadas em ``corpo`` (as entradas de uma versão).

    Devolve texto vazio quando ninguém de fora dos mantenedores é creditado.
    """
    fora = {login.casefold() for login in mantenedores}
    creditos: dict[str, tuple[str, set[int], set[int]]] = {}
    for tipo, login, numeros in mencoes(corpo):
        if login.casefold() in fora:
            continue
        _, prs, issues = creditos.setdefault(login.casefold(), (login, set(), set()))
        (prs if tipo == "Contribuição" else issues).update(numeros)
    if not creditos:
        return ""
    linhas = ["### Agradecimentos", ""]
    for login, prs, issues in sorted(creditos.values(), key=lambda c: c[0].casefold()):
        feitos = []
        if prs:
            feitos.append(f"contribuição ({', '.join(f'#{n}' for n in sorted(prs))})")
        if issues:
            feitos.append(f"relato ({', '.join(f'#{n}' for n in sorted(issues))})")
        linhas.append(f"- @{login}: {'; '.join(feitos)}")
    return "\n".join(linhas) + "\n"


def main() -> int:
    """Atualiza o README, confere a sincronia (``--check``) ou imprime os agradecimentos de ``[Unreleased]``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--check", action="store_true", help="falha se a seção do README divergir, sem escrever")
    modo.add_argument(
        "--agradecimentos", action="store_true",
        help="imprime a subseção Agradecimentos das entradas de [Unreleased] do CHANGELOG",
    )
    parser.add_argument("--raiz", type=Path, default=RAIZ, help="raiz do repositório")
    argumentos = parser.parse_args()
    raiz = argumentos.raiz
    try:
        if argumentos.agradecimentos:
            changelog = (raiz / "CHANGELOG.md").read_text(encoding="utf-8")
            unreleased = re.split(r"^## ", changelog.partition("## [Unreleased]")[2], maxsplit=1, flags=re.M)[0]
            print(agradecimentos(unreleased, ler_dados(raiz).mantenedores), end="")
            return 0
        readme = raiz / "README.md"
        atual = readme.read_text(encoding="utf-8")
        novo = substituir_bloco(atual, renderizar(*levantar(raiz)))
    except (OSError, ValueError, ValidationError) as erro:
        print(f"Contribuidores: {erro}", file=sys.stderr)
        return 1
    if atual == novo:
        return 0
    if argumentos.check:
        print("Divergente: README.md; rode uv run python scripts/gerar_contribuidores.py", file=sys.stderr)
        return 1
    readme.write_text(novo, encoding="utf-8")
    print("Atualizado: README.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
