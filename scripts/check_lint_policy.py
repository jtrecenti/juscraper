"""Confere as supressões em linha do Ruff: o `# noqa` de `src/` só vale se constar da lista de exceções aceitas."""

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
        erros = conferir_noqa(raiz)
    except (OSError, ValueError, TypeError) as erro:
        sys.stderr.write(f"Política de lint inválida: {erro}\n")
        return 1
    if erros:
        sys.stderr.write("\n".join(erros) + "\n")
        return 1
    sys.stdout.write("Política de lint válida: toda supressão em linha de src/ consta da lista de exceções aceitas.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
