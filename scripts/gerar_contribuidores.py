"""Gera a seção Contribuidores do README a partir do git log, do CHANGELOG e de contribuidores.toml, sem rede.

Dois níveis, e cada pessoa aparece uma vez (critérios em CONTRIBUTING.md >
Contribuidores):

- Mantenedores: os logins de ``mantenedores`` em ``contribuidores.toml``;
- Contribuidores: primeiro quem é autor ou coautor (trailer ``Co-authored-by``)
  de commit ou foi creditado por "Contribuição de @x (#PR)" no CHANGELOG; no fim
  da mesma lista, quem só relatou, por "Relato de @x (#issue)" no CHANGELOG ou
  por relato anterior à regra em ``contribuidores.toml``. Mantenedores ficam
  fora dessa lista.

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
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

RAIZ = Path(__file__).resolve().parents[1]
INICIO = "<!-- contribuidores:inicio -->"
FIM = "<!-- contribuidores:fim -->"
LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
NOREPLY = re.compile(rf"^(?:\d+\+)?({LOGIN})@users\.noreply\.github\.com$", re.IGNORECASE)
IDENTIDADE = re.compile(r"^\s*(.*?)\s*<([^<>\s]+)>\s*$")
# "Contribuição de @x (#517)" e "Relato de @x (#713, #714)"; o @ é opcional (entradas antigas não o têm).
MENCAO = re.compile(rf"\b(Contribuição|Relato) de @?({LOGIN}) \((#\d+(?:, #\d+)*)\)")


class Modelo(BaseModel):
    """Rejeita campos desconhecidos no arquivo de dados."""

    model_config = ConfigDict(extra="forbid")


class RelatoAntigo(Modelo):
    """Issue anterior à regra do CHANGELOG e o PR que a resolveu, a evidência do relato."""

    login: str = Field(pattern=f"^{LOGIN}$")
    issue: int
    pr: int


class Dados(Modelo):
    """Conteúdo de ``contribuidores.toml``."""

    mantenedores: list[str] = Field(min_length=1)
    excluidos: list[str] = Field(default_factory=list)
    relatos: list[RelatoAntigo] = Field(default_factory=list)


def _git(raiz: Path, *argumentos: str) -> str:
    """Saída do git no repositório ``raiz``."""
    resultado = subprocess.run(
        ["git", "-C", str(raiz), *argumentos], capture_output=True, encoding="utf-8", check=False,
    )
    if resultado.returncode != 0:
        raise ValueError(f"git {' '.join(argumentos)} falhou: {resultado.stderr.strip()}")
    return resultado.stdout


def ler_dados(raiz: Path) -> Dados:
    """Lê e valida ``contribuidores.toml``."""
    with (raiz / "contribuidores.toml").open("rb") as arquivo:
        return Dados.model_validate(tomllib.load(arquivo))


def identidades(raiz: Path) -> set[str]:
    """"Nome <e-mail>" de autores e coautores dos commits do ``HEAD``, sem os de merge.

    Levanta ``ValueError`` com histórico raso, em que faltariam autores.
    """
    if _git(raiz, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise ValueError(
            "Histórico raso: o git log não vê todos os autores. No CI, use fetch-depth: 0 no "
            "actions/checkout; localmente, git fetch --unshallow."
        )
    saida = _git(
        raiz, "log", "--no-merges", "--format=%an <%ae>%x1f%(trailers:key=Co-authored-by,valueonly,separator=%x1f)",
        "HEAD",
    )
    return {parte.strip() for linha in saida.splitlines() for parte in linha.split("\x1f") if parte.strip()}


def canonicas(raiz: Path, brutas: Iterable[str]) -> list[str]:
    """"Nome <e-mail>" de cada identidade com o ``.mailmap`` aplicado, pelo próprio git."""
    validas = sorted(i for i in brutas if IDENTIDADE.match(i))
    return _git(raiz, "check-mailmap", *validas).splitlines() if validas else []


def mencoes(texto: str) -> list[tuple[str, str, list[int]]]:
    """Menções do CHANGELOG: ``("Contribuição" | "Relato", login, números)``, na ordem do texto."""
    return [
        (tipo, login, [int(n) for n in re.findall(r"\d+", numeros)])
        for tipo, login, numeros in MENCAO.findall(texto)
    ]


def _ordenados(logins: dict[str, str], fora: set[str]) -> list[str]:
    return sorted((login for chave, login in logins.items() if chave not in fora), key=str.casefold)


def levantar(raiz: Path) -> dict[str, list[str]]:
    """Logins de cada nível, na ordem da seção: ``Mantenedores`` e ``Contribuidores``.

    Em ``Contribuidores``, quem contribuiu vem primeiro, em ordem alfabética, e quem só relatou
    vem no fim, também em ordem alfabética.
    """
    dados = ler_dados(raiz)
    excluidos = [re.compile(padrao, re.IGNORECASE) for padrao in dados.excluidos]
    # Chave em minúsculas (o GitHub não diferencia), valor com a grafia da primeira ocorrência.
    contribuidores: dict[str, str] = {}
    relatores: dict[str, str] = {}
    sem_login = set()
    for canonica in canonicas(raiz, identidades(raiz)):
        if any(padrao.search(canonica) for padrao in excluidos):
            continue
        achado = NOREPLY.match(IDENTIDADE.match(canonica).group(2))  # type: ignore[union-attr]
        if achado is None:
            sem_login.add(canonica)
        else:
            contribuidores.setdefault(achado.group(1).casefold(), achado.group(1))
    if sem_login:
        raise ValueError(
            "Sem login do GitHub para " + ", ".join(sorted(sem_login)) + ". Acrescente ao .mailmap a linha "
            "'Nome <ID+login@users.noreply.github.com> <e-mail do commit>' (CONTRIBUTING.md > Contribuidores)."
        )
    for tipo, login, _ in mencoes((raiz / "CHANGELOG.md").read_text(encoding="utf-8")):
        (contribuidores if tipo == "Contribuição" else relatores).setdefault(login.casefold(), login)
    for relato in dados.relatos:
        relatores.setdefault(relato.login.casefold(), relato.login)
    mantenedores = {login.casefold() for login in dados.mantenedores}
    return {
        "Mantenedores": list(dados.mantenedores),
        "Contribuidores": [
            *_ordenados(contribuidores, mantenedores),
            *_ordenados(relatores, mantenedores | contribuidores.keys()),
        ],
    }


def renderizar(niveis: dict[str, list[str]]) -> str:
    """O bloco do README entre os marcadores, com os marcadores: uma linha de logins por nível."""
    linhas = [INICIO, "### Contribuidores", ""]
    for titulo, logins in niveis.items():
        if logins:
            perfis = ", ".join(f"[`{login}`](https://github.com/{login})" for login in logins)
            linhas.extend([f"**{titulo}**: {perfis}.", ""])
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
        novo = substituir_bloco(atual, renderizar(levantar(raiz)))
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
