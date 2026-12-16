#!/usr/bin/env python3
"""Script para automatizar o processo de release do juscraper."""

import argparse
import importlib.util
import re
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType


def run_command(cmd: str, *, check: bool = True) -> subprocess.CompletedProcess:
    """Executa um comando, sem shell: os argumentos saem de ``shlex.split(cmd)``."""
    print(f"Executando: {cmd}")
    result = subprocess.run(shlex.split(cmd), capture_output=True, encoding="utf-8", check=False)
    if check and result.returncode != 0:
        print(f"Erro ao executar comando: {cmd}")
        print(f"Stdout: {result.stdout}")
        print(f"Stderr: {result.stderr}")
        sys.exit(1)
    return result


def get_current_version() -> str:
    """Obtém a versão atual do pyproject.toml."""
    pyproject_path = Path("pyproject.toml")
    if not pyproject_path.exists():
        print("Arquivo pyproject.toml não encontrado!")
        sys.exit(1)

    content = pyproject_path.read_text(encoding="utf-8")
    match = re.search(r'version = "([^"]+)"', content)
    if not match:
        print("Versão não encontrada no pyproject.toml!")
        sys.exit(1)

    return match.group(1)


def update_version(new_version: str) -> None:
    """Atualiza a versão no pyproject.toml."""
    pyproject_path = Path("pyproject.toml")
    content = pyproject_path.read_text(encoding="utf-8")

    # Atualiza a versão
    content = re.sub(
        r'version = "[^"]+"',
        f'version = "{new_version}"',
        content
    )

    pyproject_path.write_text(content, encoding="utf-8")
    print(f"Versão atualizada para {new_version}")


def _localizar_unreleased(conteudo: str) -> tuple[re.Match[str], re.Match[str]]:
    """Devolve o título ``## [Unreleased]`` e o link ``[Unreleased]: ...`` do fim do CHANGELOG.

    Levanta ``ValueError`` quando falta a seção ou o link, ou quando o link vem antes dela.
    """
    secoes = list(re.finditer(r"^## \[Unreleased\][ \t]*$", conteudo, flags=re.MULTILINE))
    if len(secoes) != 1:
        raise ValueError("CHANGELOG.md precisa de exatamente uma seção '## [Unreleased]'.")
    link = re.search(
        r"^\[Unreleased\]: (?P<base>\S+/compare/)(?P<anterior>\S+)\.\.\.HEAD[ \t]*$",
        conteudo,
        flags=re.MULTILINE,
    )
    if link is None or link.start() < secoes[0].end():
        raise ValueError("CHANGELOG.md precisa do link '[Unreleased]: .../compare/<tag>...HEAD' no fim.")
    return secoes[0], link


def _contribuidores() -> ModuleType:
    """``scripts/gerar_contribuidores.py``, carregado pelo caminho (``scripts/`` não é pacote)."""
    caminho = Path(__file__).with_name("gerar_contribuidores.py")
    spec = importlib.util.spec_from_file_location("gerar_contribuidores", caminho)
    if spec is None or spec.loader is None:
        raise ImportError(f"Não foi possível carregar {caminho}.")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def corpo_unreleased(conteudo: str) -> str:
    """Texto das entradas de ``[Unreleased]``, até a próxima versão ou o link do fim."""
    secao, link = _localizar_unreleased(conteudo)
    return re.split(r"^## ", conteudo[secao.end():link.start()], maxsplit=1, flags=re.MULTILINE)[0]


def promover_unreleased(conteudo: str, versao: str, data: str, agradecimentos: str = "") -> str:
    """Transforma ``[Unreleased]`` na seção ``[versao] - data`` do CHANGELOG.

    Segue o passo 2 do método 2 do PUBLISHING.md: as entradas de ``[Unreleased]``
    passam à versão nova, um ``[Unreleased]`` vazio fica acima dela e, nos links do
    fim do arquivo, ``[Unreleased]`` passa a comparar a partir da tag nova, que
    ganha o link da comparação com a tag anterior. ``agradecimentos`` (a subseção
    ``### Agradecimentos``, ver ``gerar_contribuidores.agradecimentos``), quando
    não vazio, fecha a seção da versão nova. O resto do texto não muda.
    Levanta ``ValueError`` quando falta a seção ou o link de ``[Unreleased]`` ou
    quando a versão já está no arquivo.
    """
    if re.search(rf"^## \[{re.escape(versao)}\]", conteudo, flags=re.MULTILINE):
        raise ValueError(f"CHANGELOG.md já tem a seção [{versao}].")
    secao, link = _localizar_unreleased(conteudo)
    base, anterior = link["base"], link["anterior"]
    entradas = corpo_unreleased(conteudo)
    corpo = entradas
    if agradecimentos:
        corpo = entradas.rstrip("\n") + "\n\n" + agradecimentos.rstrip("\n") + "\n\n"
    return (
        conteudo[:secao.end()]
        + f"\n\n## [{versao}] - {data}"
        + corpo
        + conteudo[secao.end() + len(entradas):link.start()]
        + f"[Unreleased]: {base}v{versao}...HEAD\n[{versao}]: {base}{anterior}...v{versao}"
        + conteudo[link.end():]
    )


def unreleased_vazio(conteudo: str) -> bool:
    """Diz se ``[Unreleased]`` não tem entradas: só linhas em branco ou subtítulos ``###``.

    A seção vai até o próximo ``## `` ou até o link ``[Unreleased]:`` do fim do arquivo.
    """
    corpo = corpo_unreleased(conteudo)
    return all(not linha.strip() or linha.startswith("### ") for linha in corpo.splitlines())


def preparar_changelog(version: str) -> str:
    """Lê o CHANGELOG.md e devolve o texto com ``[Unreleased]`` promovido à versão nova.

    A seção da versão nova termina com a subseção ``### Agradecimentos`` de quem as
    entradas creditam ("Contribuição de @x (#PR)", "Relato de @x (#issue)"), fora os
    mantenedores de ``contribuidores.toml``. Encerra o script se um dos arquivos faltar
    ou estiver fora do formato esperado e avisa, sem impedir o release, quando
    ``[Unreleased]`` não tem entradas.
    """
    try:
        conteudo = Path("CHANGELOG.md").read_text(encoding="utf-8")
        contribuidores = _contribuidores()
        mantenedores = contribuidores.ler_dados(Path()).mantenedores
        agradecimentos = contribuidores.agradecimentos(corpo_unreleased(conteudo), mantenedores)
        data = datetime.now().astimezone().strftime("%Y-%m-%d")
        changelog = promover_unreleased(conteudo, version, data, agradecimentos)
    except (OSError, ValueError) as erro:
        print(f"CHANGELOG.md não pode ser atualizado: {erro}")
        sys.exit(1)
    if unreleased_vazio(conteudo):
        print(f"Aviso: [Unreleased] do CHANGELOG.md está vazio; a seção [{version}] sairá sem entradas.")
    return changelog


def tag_existe(tag: str) -> bool:
    """Diz se a tag já existe no repositório local ou no ``origin``, por consultas somente leitura.

    Levanta ``RuntimeError`` quando a tag não está nas refs locais e o ``origin`` não pôde
    ser consultado (sem rede, sem remoto ou sem acesso). O ``git ls-remote --exit-code``
    sai com 2 quando o remoto respondeu sem a tag.
    """
    if run_command(f"git show-ref --verify --quiet refs/tags/{tag}", check=False).returncode == 0:
        return True
    remoto = run_command(f"git ls-remote --exit-code --tags origin refs/tags/{tag}", check=False)
    if remoto.returncode not in (0, 2):
        raise RuntimeError(f"Não foi possível consultar as tags do origin: {remoto.stderr.strip()}")
    return remoto.returncode == 0


def main() -> None:
    """Entry point for the release script."""
    parser = argparse.ArgumentParser(description="Script de release do juscraper")
    parser.add_argument("version", help="Nova versão (ex: 0.2.0)")
    parser.add_argument("--dry-run", action="store_true", help="Apenas simula as ações")
    parser.add_argument("--skip-tests", action="store_true", help="Pula a execução dos testes")

    args = parser.parse_args()

    # Validação da versão
    if not re.match(r'^\d+\.\d+\.\d+$', args.version):
        print("Formato de versão inválido! Use o formato: X.Y.Z")
        sys.exit(1)

    current_version = get_current_version()
    print(f"Versão atual: {current_version}")
    print(f"Nova versão: {args.version}")

    # Confere o CHANGELOG.md antes de qualquer alteração, inclusive no dry run
    changelog = preparar_changelog(args.version)

    # Confere a tag, local e no origin, também no dry run, para não deixar commit de versão sem tag
    try:
        existe = tag_existe(f"v{args.version}")
    except RuntimeError as erro:
        print(erro)
        if not args.dry_run:
            print("Sem confirmar que a tag está livre no origin, nenhum arquivo foi alterado.")
            sys.exit(1)
        print(f"Aviso: o dry run segue sem conferir a tag v{args.version} no origin.")
        existe = False
    if existe:
        print(f"A tag v{args.version} já existe! Nenhum arquivo foi alterado.")
        sys.exit(1)

    if args.dry_run:
        print("=== MODO DRY RUN - Nenhuma alteração será feita ===")
        return

    # Verifica se o repositório está limpo
    result = run_command("git status --porcelain")
    if result.stdout.strip():
        print("Repositório tem alterações não commitadas!")
        print("Faça commit das alterações antes de fazer o release.")
        sys.exit(1)

    # Executa testes e linting se não foi solicitado para pular
    if not args.skip_tests:
        print("Executando linting...")
        # Gate de lint do CI: os hooks do pre-commit; a suíte offline roda no passo seguinte
        run_command("uv run pre-commit run --all-files")

        print("Executando testes...")
        run_command("uv run pytest -n 2 tests/ -v")

    # Atualiza versão
    update_version(args.version)

    # Atualiza changelog
    Path("CHANGELOG.md").write_text(changelog, encoding="utf-8")
    print(f"CHANGELOG.md atualizado com versão {args.version}")

    # Commit das alterações
    run_command('git add pyproject.toml CHANGELOG.md')
    run_command(f'git commit -m "chore: bump version to {args.version}"')

    # Cria tag
    run_command(f'git tag -a v{args.version} -m "Release version {args.version}"')

    print(f"\n✅ Release {args.version} preparado!")
    print("Para finalizar:")
    print("1. git push origin main")
    print(f"2. git push origin v{args.version}")
    print(f"3. Criar release no GitHub com a tag v{args.version}")


if __name__ == "__main__":
    main()
