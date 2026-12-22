"""Confere a adoção gradual de lint sem permitir novas dispensas por arquivo."""

import argparse
import contextlib
import json
import re
import shutil
import subprocess
import sys
import tokenize
import tomllib
from pathlib import Path, PurePosixPath

# Só os testes têm dispensa temporária. Diretório que já cumpre a régua inteira
# recusa caminho no ruff.toml atual (a base ainda pode tê-lo, e retirá-lo passa).
DIRETORIOS_SEM_DISPENSA = {
    "src/": (
        "corrija o código ou, se for exceção deliberada, use # noqa: CÓDIGO - justificativa na linha "
        "(o `# noqa` de `src/` só vale se constar de scripts/noqa_aceitos.toml, com o critério). "
        "Se a branch é anterior ao fim dessas dispensas, "
        "integre a main (merge ou rebase) e fique com o ruff.toml dela"
    ),
}


def ler_excecoes(texto: str) -> set[tuple[str, str]]:
    """Lê apenas caminhos literais e códigos completos da configuração central."""
    configuracao = tomllib.loads(texto)
    if set(configuracao) != {"extend", "lint"} or configuracao["extend"] != "pyproject.toml":
        raise ValueError("ruff.toml deve estender pyproject.toml e conter apenas as dispensas temporárias.")
    lint = configuracao["lint"]
    if not isinstance(lint, dict) or set(lint) != {"extend-per-file-ignores"}:
        raise ValueError("ruff.toml deve conter somente lint.extend-per-file-ignores.")
    tabela = lint["extend-per-file-ignores"]
    if not isinstance(tabela, dict):
        raise TypeError("As dispensas devem formar uma tabela por arquivo.")
    pares = set()
    for caminho, regras in tabela.items():
        partes = PurePosixPath(caminho).parts
        if (
            not caminho.startswith(("src/", "tests/"))
            or PurePosixPath(caminho).as_posix() != caminho
            or ".." in partes
            or any(caractere in caminho for caractere in "*?[]{}!\\")
            or not caminho.endswith(".py")
        ):
            raise ValueError(f"Dispensa exige caminho literal de um arquivo Python em src/ ou tests/: {caminho}")
        if not isinstance(regras, list) or not regras:
            raise ValueError(f"Lista de dispensas vazia ou inválida: {caminho}")
        for regra in regras:
            if not isinstance(regra, str) or not PADRAO_CODIGO_COMPLETO.fullmatch(regra):
                raise ValueError(f"Dispensa exige código completo, sem famílias: {caminho}: {regra}")
            if (caminho, regra) in pares:
                raise ValueError(f"Dispensa duplicada: {caminho}: {regra}")
            pares.add((caminho, regra))
    return pares


def executar_git(raiz: Path, *argumentos: str) -> bytes:
    """Executa consultas ao histórico local, sem buscar referências pela rede."""
    executavel = shutil.which("git")
    if executavel is None:
        raise FileNotFoundError("Git não está disponível no PATH.")
    # A referência chega como argumento separado; nenhum comando usa shell.
    return subprocess.run(
        [executavel, *argumentos], cwd=raiz, check=True, capture_output=True,
    ).stdout


def medir_regras(raiz: Path) -> list[dict]:
    """Mede src e tests sem as dispensas temporárias do ruff.toml."""
    resultado = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--config", "pyproject.toml",
         "--no-cache", "--output-format", "json", "src", "tests"],
        cwd=raiz, check=False, capture_output=True, encoding="utf-8",
    )
    if resultado.returncode not in {0, 1}:
        raise ValueError(f"Ruff não conseguiu medir o código: {resultado.stderr.strip()}")
    achados: list[dict] = json.loads(resultado.stdout)
    for achado in achados:
        achado["filename"] = Path(achado["filename"]).relative_to(raiz).as_posix()
    return achados


def pares_dos_achados(achados: list[dict]) -> set[tuple[str, str]]:
    """Agrupa as ocorrências pela unidade de dispensa: arquivo e regra."""
    return {(achado["filename"], achado["code"]) for achado in achados}


def recusar_diretorios_sem_dispensa(excecoes: set[tuple[str, str]]) -> None:
    """Recusa dispensa em diretório que já cumpre a régua inteira, com a orientação dele."""
    for caminho, _ in sorted(excecoes):
        for prefixo, orientacao in DIRETORIOS_SEM_DISPENSA.items():
            if caminho.startswith(prefixo):
                raise ValueError(f"{prefixo} não tem dispensa no ruff.toml: {orientacao}: {caminho}")


def excecoes_da_base(raiz: Path, revisao: str) -> set[tuple[str, str]]:
    """Lê as dispensas do ruff.toml versionado na base."""
    if "ruff.toml" not in executar_git(raiz, "ls-tree", "--name-only", revisao).decode().splitlines():
        raise ValueError(
            f"A base {revisao[:12]} não tem ruff.toml: é anterior à adoção da régua (#396). "
            "Atualize a referência com git fetch e integre a main à branch (merge ou rebase).",
        )
    return ler_excecoes(executar_git(raiz, "show", f"{revisao}:ruff.toml").decode())


ARQUIVO_NOQA_ACEITOS = "scripts/noqa_aceitos.toml"
PADRAO_CODIGO_COMPLETO = re.compile(r"[A-Z]+[0-9]{3,4}")
# Cobre também a diretiva de arquivo inteiro do Ruff e do flake8 (prefixo ruff: ou flake8: antes do noqa).
PADRAO_NOQA = re.compile(
    r"#\s*(?:(?:ruff|flake8)\s*:\s*)?noqa\s*:\s*"
    r"(?P<codigos>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)(?P<resto>[^#]*)",
    re.IGNORECASE,
)


def ler_noqa_aceitos(texto: str) -> dict[tuple[str, str], str]:
    """Lê a lista de ``# noqa`` aceitos em ``src/``: ``(arquivo, código)`` e o critério que o justifica."""
    configuracao = tomllib.loads(texto)
    lista = configuracao.get("aceito", [])
    if set(configuracao) - {"aceito"} or not isinstance(lista, list):
        raise ValueError(f"{ARQUIVO_NOQA_ACEITOS} deve conter só a lista [[aceito]].")
    aceitos: dict[tuple[str, str], str] = {}
    for item in lista:
        if not isinstance(item, dict) or set(item) != {"arquivo", "codigo", "criterio"}:
            raise ValueError(f"{ARQUIVO_NOQA_ACEITOS}: cada [[aceito]] tem arquivo, codigo e criterio.")
        arquivo, codigo, criterio = item["arquivo"], item["codigo"], item["criterio"]
        if not (isinstance(arquivo, str) and arquivo.startswith("src/") and arquivo.endswith(".py")):
            raise ValueError(f"{ARQUIVO_NOQA_ACEITOS}: arquivo Python de src/ esperado, recebido {arquivo!r}.")
        if not (isinstance(codigo, str) and PADRAO_CODIGO_COMPLETO.fullmatch(codigo)):
            raise ValueError(f"{ARQUIVO_NOQA_ACEITOS}: código completo esperado, recebido {codigo!r}.")
        if not (isinstance(criterio, str) and criterio.strip()):
            raise ValueError(f"{ARQUIVO_NOQA_ACEITOS}: {arquivo}: {codigo} sem criterio.")
        if (arquivo, codigo) in aceitos:
            raise ValueError(f"{ARQUIVO_NOQA_ACEITOS}: entrada duplicada: {arquivo}: {codigo}.")
        aceitos[arquivo, codigo] = criterio
    return aceitos


def noqa_de_src(raiz: Path) -> list[tuple[str, int, str, str]]:
    """Cada ``# noqa: CÓDIGO`` dos comentários de ``src/``: arquivo, linha, código e o que vem depois dos códigos."""
    achados: list[tuple[str, int, str, str]] = []
    for arquivo in sorted((raiz / "src").rglob("*.py")):
        relativo = arquivo.relative_to(raiz).as_posix()
        if "noqa" not in arquivo.read_text(encoding="utf-8", errors="replace"):
            continue
        # Arquivo que não tokeniza (erro de sintaxe) fica para o Ruff, que o acusa como invalid-syntax.
        with contextlib.suppress(SyntaxError, tokenize.TokenError), tokenize.open(arquivo) as origem:
            for token in tokenize.generate_tokens(origem.readline):
                if token.type != tokenize.COMMENT:
                    continue
                for encontrado in PADRAO_NOQA.finditer(token.string):
                    resto = encontrado["resto"].strip()
                    achados.extend(
                        (relativo, token.start[0], codigo, resto)
                        for codigo in re.split(r"\s*,\s*", encontrado["codigos"].upper())
                    )
    return achados


def conferir_noqa(raiz: Path) -> list[str]:
    """Rejeita ``# noqa`` de ``src/`` fora da lista, sem justificativa na linha ou obsoleto na lista."""
    aceitos = ler_noqa_aceitos((raiz / ARQUIVO_NOQA_ACEITOS).read_text(encoding="utf-8"))
    achados = noqa_de_src(raiz)
    erros = []
    for arquivo, linha, codigo, resto in achados:
        if (arquivo, codigo) not in aceitos:
            erros.append(
                f"{arquivo}:{linha}: # noqa: {codigo} fora da lista de exceções aceitas: corrija o código "
                f"ou, se for exceção deliberada, registre-a em {ARQUIVO_NOQA_ACEITOS} com o critério "
                "(a lista só cresce com revisão: dívida de lint se corrige no código)",
            )
        elif not resto.startswith("-") or not resto.lstrip("- ").strip():
            erros.append(f"{arquivo}:{linha}: # noqa: {codigo} sem justificativa (use # noqa: {codigo} - motivo)")
    usados = {(arquivo, codigo) for arquivo, _, codigo, _ in achados}
    erros.extend(
        f"{ARQUIVO_NOQA_ACEITOS}: remova a exceção obsoleta, sem # noqa no arquivo: {arquivo}: {codigo}"
        for arquivo, codigo in sorted(set(aceitos) - usados)
    )
    return erros


def conferir(raiz: Path, referencia: str) -> list[str]:
    """Rejeita dispensas novas, obsoletas e violações não dispensadas."""
    excecoes = ler_excecoes((raiz / "ruff.toml").read_text(encoding="utf-8"))
    recusar_diretorios_sem_dispensa(excecoes)
    revisao = executar_git(raiz, "merge-base", "HEAD", referencia).decode().strip()
    anteriores = excecoes_da_base(raiz, revisao)
    achados = medir_regras(raiz)
    erros = []
    for caminho, regra in sorted(excecoes - anteriores):
        erros.append(f"Nova dispensa proibida: {caminho}: {regra}")
    for caminho, regra in sorted(excecoes - pares_dos_achados(achados)):
        erros.append(f"Remova a dispensa obsoleta: {caminho}: {regra}")
    erros.extend(
        f"{achado['filename']}:{achado['location']['row']}: {achado['code']}: {achado['message']}"
        for achado in achados if (achado["filename"], achado["code"]) not in excecoes
    )
    erros.extend(conferir_noqa(raiz))
    return erros


def main() -> int:
    """Executa o mesmo controle no pre-commit e no CI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", default="origin/main", help="Base do PR disponível no Git local.")
    argumentos = parser.parse_args()
    raiz = Path(__file__).resolve().parents[1]
    try:
        erros = conferir(raiz, argumentos.base_ref)
    except subprocess.CalledProcessError as erro:
        sys.stderr.write(f"Falha ao consultar a base Git: {erro.stderr.decode().strip()}\n")
        sys.stderr.write("Atualize a referência com git fetch ou informe --base-ref.\n")
        return 1
    except (OSError, ValueError, TypeError) as erro:
        sys.stderr.write(f"Política de lint inválida: {erro}\n")
        return 1
    if erros:
        sys.stderr.write("\n".join(erros) + "\n")
        return 1
    sys.stdout.write("Política de lint válida: nenhuma dispensa nova ou obsoleta; código dentro da régua.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
