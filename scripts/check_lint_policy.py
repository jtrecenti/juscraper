"""Confere os caminhos de dispensa do Ruff: régua, arquivos de configuração, `# noqa` de arquivo e o de `src/`."""

import argparse
import contextlib
import io
import os
import re
import sys
import tokenize
import tomllib
from pathlib import Path

ARQUIVO_NOQA_ACEITOS = "scripts/noqa_aceitos.toml"
PADRAO_CODIGO_COMPLETO = re.compile(r"[A-Z]+[0-9]{3,4}")
PADRAO_NOQA = re.compile(
    r"#\s*noqa\s*:\s*"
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
    "lint.exclude", "lint.extend-exclude", "extend",
)
# Pastas que o Ruff não lê: as ocultas (.git, .venv), os samples (extend-exclude) e a saída do Sphinx.
PASTAS_FORA = {"samples", "_build", "__pycache__"}
CONFIGURACOES_DO_RUFF = {"ruff.toml", ".ruff.toml"}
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


def arquivos_do_repositorio(raiz: Path) -> list[Path]:
    """Os arquivos que o Ruff alcança, relativos à raiz, sem entrar nas pastas que ele não lê."""
    encontrados: list[Path] = []
    for pasta, subpastas, nomes in os.walk(raiz):
        subpastas[:] = sorted(nome for nome in subpastas if not nome.startswith(".") and nome not in PASTAS_FORA)
        encontrados.extend(Path(pasta, nome).relative_to(raiz) for nome in sorted(nomes))
    return encontrados


def conferir_configuracoes(raiz: Path, arquivos: list[Path]) -> list[str]:
    """Rejeita configuração do Ruff fora do pyproject.toml da raiz: o Ruff usa a mais próxima de cada arquivo."""
    return [
        f"{arquivo.as_posix()}: configuração do Ruff fora do pyproject.toml da raiz: a régua fica só nele"
        for arquivo in arquivos
        if arquivo.name in CONFIGURACOES_DO_RUFF or (
            arquivo.name == "pyproject.toml" and arquivo.parent != Path()
            and "ruff" in tomllib.loads((raiz / arquivo).read_text(encoding="utf-8")).get("tool", {})
        )
    ]


def comentarios(texto: str) -> list[tokenize.TokenInfo]:
    """Os comentários do código; o que não tokeniza (erro de sintaxe) fica para o Ruff, que o acusa."""
    with contextlib.suppress(SyntaxError, tokenize.TokenError):
        tokens = tokenize.generate_tokens(io.StringIO(texto).readline)
        return [token for token in tokens if token.type == tokenize.COMMENT]
    return []


def conferir_diretivas_de_arquivo(textos: dict[Path, str]) -> list[str]:
    """Rejeita ``# ruff: noqa`` e ``# flake8: noqa``, que dispensam o arquivo inteiro."""
    return [
        f"{arquivo.as_posix()}:{token.start[0]}: dispensa do arquivo inteiro proibida: "
        "corrija o código ou use # noqa: CÓDIGO - motivo na linha"
        for arquivo, texto in textos.items() if DIRETIVA_DE_ARQUIVO.search(texto)
        for token in comentarios(texto) if DIRETIVA_DE_ARQUIVO.search(token.string)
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


def noqa_de_src(textos: dict[Path, str]) -> list[tuple[str, int, str, str]]:
    """Cada ``# noqa: CÓDIGO`` dos comentários de ``src/``: arquivo, linha, código e o que vem depois dos códigos."""
    return [
        (arquivo.as_posix(), token.start[0], codigo, encontrado["resto"].strip())
        for arquivo, texto in textos.items() if arquivo.parts[0] == "src" and "noqa" in texto
        for token in comentarios(texto)
        for encontrado in PADRAO_NOQA.finditer(token.string)
        for codigo in re.split(r"\s*,\s*", encontrado["codigos"].upper())
    ]


def conferir_noqa(raiz: Path, textos: dict[Path, str]) -> list[str]:
    """Rejeita ``# noqa`` de ``src/`` fora da lista, sem justificativa na linha ou obsoleto na lista."""
    aceitos = ler_noqa_aceitos((raiz / ARQUIVO_NOQA_ACEITOS).read_text(encoding="utf-8"))
    achados = noqa_de_src(textos)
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


def conferir(raiz: Path) -> list[str]:
    """Os quatro controles, com uma leitura só de cada arquivo Python."""
    arquivos = arquivos_do_repositorio(raiz)
    textos = {
        arquivo: (raiz / arquivo).read_text(encoding="utf-8", errors="replace")
        for arquivo in arquivos if arquivo.suffix == ".py"
    }
    return (
        conferir_regua(raiz) + conferir_configuracoes(raiz, arquivos) + conferir_diretivas_de_arquivo(textos)
        + conferir_noqa(raiz, textos)
    )


def main() -> int:
    """Executa o mesmo controle no pre-commit e no CI."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    raiz = Path(__file__).resolve().parents[1]
    try:
        erros = conferir(raiz)
    except (OSError, ValueError) as erro:
        sys.stderr.write(f"Política de lint inválida: {erro}\n")
        return 1
    if erros:
        sys.stderr.write("\n".join(erros) + "\n")
        return 1
    sys.stdout.write(
        "Política de lint válida: régua do Ruff só no pyproject.toml e sem dispensa nova, nenhuma dispensa de "
        "arquivo inteiro e todo # noqa de src/ na lista de exceções aceitas.\n",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
