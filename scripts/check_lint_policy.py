"""Confere os caminhos de dispensa do Ruff: a régua do pyproject.toml, o `# noqa` de arquivo inteiro e o de `src/`."""

import argparse
import contextlib
import re
import sys
import tokenize
import tomllib
from pathlib import Path

ARQUIVO_NOQA_ACEITOS = "scripts/noqa_aceitos.toml"
PADRAO_CODIGO_COMPLETO = re.compile(r"[A-Z]+[0-9]{3,4}")
# Cobre também a diretiva de arquivo inteiro do Ruff e do flake8 (prefixo ruff: ou flake8: antes do noqa).
PADRAO_NOQA = re.compile(
    r"#\s*(?:(?:ruff|flake8)\s*:\s*)?noqa\s*:\s*"
    r"(?P<codigos>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)(?P<resto>[^#]*)",
    re.IGNORECASE,
)


# Dispensas permanentes da régua do Ruff no pyproject.toml. Dispensa nova se corrige no código ou vai na linha, com o
# código e o motivo; mudar a régua é decisão de política, e quem a toma atualiza esta cópia no mesmo PR.
REGUA_PERMANENTE = {
    "lint.ignore": ["RUF001", "RUF002", "RUF003", "TRY003", "PLR2004"],
    "lint.per-file-ignores": {
        "tests/**": ["S", "ANN", "D100", "D101", "D102", "D103", "D104", "D105", "D106", "D107"],
        "scripts/**": ["T201", "S603", "S607"],
    },
    "extend-exclude": ["tests/*/samples", "*.ipynb"],
}
# Toda chave de [tool.ruff] que dispensa regra ou arquivo: a que não está na cópia acima não pode aparecer.
CHAVES_DE_DISPENSA = (
    "exclude", "extend-exclude", "per-file-ignores", "extend-per-file-ignores",
    "lint.ignore", "lint.extend-ignore", "lint.per-file-ignores", "lint.extend-per-file-ignores",
    "lint.exclude", "lint.extend-exclude",
)
PASTAS_COM_PYTHON = ("src", "tests", "scripts", "docs")
DIRETIVA_DE_ARQUIVO = re.compile(r"#\s*(?:ruff|flake8)\s*:\s*noqa\b", re.IGNORECASE)


def conferir_regua(raiz: Path) -> list[str]:
    """Rejeita dispensa da régua do Ruff no pyproject.toml fora da cópia ``REGUA_PERMANENTE``."""
    ruff = tomllib.loads((raiz / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get("ruff", {})
    erros = []
    for chave in CHAVES_DE_DISPENSA:
        secao, _, nome = chave.rpartition(".")
        valor = (ruff.get(secao, {}) if secao else ruff).get(nome)
        if valor != REGUA_PERMANENTE.get(chave):
            erros.append(
                f"pyproject.toml: tool.ruff.{chave} difere da régua permanente: dispensa nova se corrige no código "
                "ou vai na linha (# noqa: CÓDIGO - motivo); mudar a régua é decisão de política, que atualiza também "
                "REGUA_PERMANENTE em scripts/check_lint_policy.py",
            )
    return erros


def arquivos_python(raiz: Path) -> list[Path]:
    """Os ``.py`` das pastas de código, sem os samples e a saída do Sphinx."""
    return sorted(
        arquivo for pasta in PASTAS_COM_PYTHON for arquivo in (raiz / pasta).rglob("*.py")
        if "samples" not in arquivo.relative_to(raiz).parts and "_build" not in arquivo.relative_to(raiz).parts
    )


def comentarios(arquivo: Path) -> list[tokenize.TokenInfo]:
    """Os comentários do arquivo; o que não tokeniza (erro de sintaxe) fica para o Ruff, que o acusa."""
    with contextlib.suppress(SyntaxError, tokenize.TokenError, UnicodeDecodeError), tokenize.open(arquivo) as origem:
        return [token for token in tokenize.generate_tokens(origem.readline) if token.type == tokenize.COMMENT]
    return []


def conferir_diretivas_de_arquivo(raiz: Path) -> list[str]:
    """Rejeita ``# ruff: noqa`` e ``# flake8: noqa``, que dispensam o arquivo inteiro."""
    return [
        f"{arquivo.relative_to(raiz).as_posix()}:{token.start[0]}: dispensa do arquivo inteiro proibida: "
        "corrija o código ou use # noqa: CÓDIGO - motivo na linha"
        for arquivo in arquivos_python(raiz)
        if "noqa" in arquivo.read_text(encoding="utf-8", errors="replace")
        for token in comentarios(arquivo) if DIRETIVA_DE_ARQUIVO.search(token.string)
    ]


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


def main() -> int:
    """Executa o mesmo controle no pre-commit e no CI."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    raiz = Path(__file__).resolve().parents[1]
    try:
        erros = conferir_regua(raiz) + conferir_diretivas_de_arquivo(raiz) + conferir_noqa(raiz)
    except (OSError, ValueError, TypeError) as erro:
        sys.stderr.write(f"Política de lint inválida: {erro}\n")
        return 1
    if erros:
        sys.stderr.write("\n".join(erros) + "\n")
        return 1
    sys.stdout.write(
        "Política de lint válida: régua do Ruff sem dispensa nova, nenhuma dispensa de arquivo inteiro e todo "
        "# noqa de src/ na lista de exceções aceitas.\n",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
