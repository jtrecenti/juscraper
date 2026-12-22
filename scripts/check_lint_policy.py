"""Confere os caminhos de supressão: régua e configuração do Ruff, `# noqa` de arquivo e de `src/`, e o motivo na linha.

Toda supressão em linha (`noqa`, `type: ignore`, `pylint:`, `nosec`, `nosemgrep`, `pragma: no cover`) traz o motivo
na própria linha ou num comentário sozinho na linha logo acima. Na mesma linha, o `noqa` e o `pragma` o aceitam depois
de ` - `; nas outras, a ferramenta leria o texto como código ou nome de regra, e o motivo vai depois de outro `#`. O
`nosec` e o `nosemgrep` nomeiam o que dispensam. Em `tests/`, o filtro que ignora aviso sem dizer a mensagem também
leva motivo.
"""

import argparse
import ast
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
# Dispensam o arquivo inteiro: o noqa do Ruff, o skip-file do pylint e o ignore-errors do mypy.
DIRETIVA_DE_ARQUIVO = re.compile(
    r"#\s*(?:(?:ruff|flake8)\s*:\s*noqa\b|pylint\s*:\s*skip-file\b|mypy\s*:\s*ignore-errors\b)", re.IGNORECASE,
)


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
    """Rejeita ``# ruff: noqa``, ``# flake8: noqa``, ``# pylint: skip-file`` e ``# mypy: ignore-errors``."""
    return [
        f"{arquivo.as_posix()}:{token.start[0]}: dispensa do arquivo inteiro proibida: "
        "corrija o código ou dispense na linha, com o código e o motivo"
        for arquivo, texto in textos.items() if DIRETIVA_DE_ARQUIVO.search(texto)
        for token in comentarios(texto) if DIRETIVA_DE_ARQUIVO.search(token.string)
    ]


# Diretivas de supressão, no início de um trecho de comentário (o texto entre dois `#`).
DIRETIVAS = {
    "noqa": re.compile(r"noqa\b\s*:?\s*(?P<codigos>[A-Z]+[0-9]+(?:[\s,]+[A-Z]+[0-9]+)*)?", re.IGNORECASE),
    "type: ignore": re.compile(r"type:\s*ignore\b(?P<codigos>\[[^\]]*\])?"),
    "pylint": re.compile(r"pylint:\s*[\w-]+\s*=\s*(?P<codigos>[\w-]+(?:\s*,\s*[\w-]+)*)"),
    "nosec": re.compile(r"nosec\b:?(?P<codigos>(?:[\s,]+B\d{3})*)", re.IGNORECASE),
    "nosemgrep": re.compile(r"nosem(?:grep)?\b(?::\s*(?P<codigos>[\w.-]+(?:\s*,\s*[\w.-]+)*))?", re.IGNORECASE),
    "pragma: no cover": re.compile(r"pragma:?\s*no\s*cover\b(?P<codigos>)", re.IGNORECASE),
}
# Onde o motivo pode vir logo depois da diretiva, separado por " - ".
MOTIVO_COM_HIFEN = {"noqa", "pragma: no cover"}
EXIGEM_CODIGO = {"nosec", "nosemgrep"}
TEXTO = re.compile(r"[^\W\d_]")


def diretivas(comentario: str) -> list[tuple[str, str, re.Match[str] | None]]:
    """Cada trecho do comentário (o texto entre dois `#`), com a diretiva com que começa, se começa com uma."""
    resultado = []
    for trecho in (parte.strip() for parte in comentario.split("#")[1:]):
        nome, encontrado = next(
            ((nome, padrao.match(trecho)) for nome, padrao in DIRETIVAS.items() if padrao.match(trecho)), ("", None),
        )
        resultado.append((trecho, nome, encontrado))
    return resultado


def problemas_da_linha(comentario: str, *, motivo_acima: bool) -> list[str]:
    """O que falta numa linha de comentário com supressão: código, motivo, ou motivo onde a ferramenta o leria."""
    problemas, achadas, tem_motivo = [], [], motivo_acima
    for trecho, nome, encontrado in diretivas(comentario):
        if encontrado is None:
            tem_motivo = tem_motivo or bool(TEXTO.search(trecho))
            continue
        if nome == "noqa" and not encontrado["codigos"]:
            continue  # sem código: é o PGH004 do Ruff, ou prosa que começa com a palavra
        achadas.append(nome)
        resto = trecho[encontrado.end():].strip()
        if nome in EXIGEM_CODIGO and not (encontrado["codigos"] or "").strip(" ,"):
            problemas.append(f"{nome} sem o código do que dispensa")
        if nome in MOTIVO_COM_HIFEN and resto.startswith("-"):
            tem_motivo = tem_motivo or bool(TEXTO.search(resto))
        elif resto:
            separador = "- motivo" if nome in MOTIVO_COM_HIFEN else "# motivo"
            problemas.append(f"texto depois de {nome} fora do formato: o motivo vai em {separador!r}")
    if achadas and not tem_motivo:
        problemas.append(f"{', '.join(achadas)} sem motivo na linha")
    return problemas


def _constante(no: ast.expr | None) -> str | None:
    return no.value if isinstance(no, ast.Constant) and isinstance(no.value, str) else None


def _ignora_sem_mensagem(acao: str | None, mensagem: str | None) -> bool:
    """Ação ``ignore`` com mensagem vazia (ou só ``.*``). Mensagem ``None`` é a que não se lê no fonte."""
    return acao is not None and acao.startswith("ignore") and mensagem is not None and not mensagem.strip(" .*")


def _filtro_do_pytest_amplo(filtro: str | None) -> bool:
    """Filtro no formato do pytest, ``acao:mensagem:categoria``."""
    if filtro is None:
        return False
    acao, _, resto = filtro.partition(":")
    return _ignora_sem_mensagem(acao, resto.partition(":")[0])


def filtros_de_aviso_amplos(texto: str) -> list[tuple[int, int]]:
    """Linhas (início e fim) de cada filtro que ignora aviso sem dizer qual mensagem.

    São o ``simplefilter("ignore")``, o ``catch_warnings(action="ignore")``, o ``filterwarnings("ignore")`` sem
    mensagem e o filtro do pytest ``"ignore::Classe"``, no ``mark.filterwarnings`` ou no ``addinivalue_line``.
    """
    try:
        arvore = ast.parse(texto)
    except SyntaxError:
        return []  # o Ruff aponta o erro de sintaxe
    amplos = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        funcao, args, por_nome = no.func, no.args, {k.arg: k.value for k in no.keywords}
        nome = getattr(funcao, "attr", getattr(funcao, "id", ""))
        dono = getattr(funcao, "value", None)
        if nome == "filterwarnings" and "mark" in {getattr(dono, "attr", None), getattr(dono, "id", None)}:
            amplo = any(_filtro_do_pytest_amplo(_constante(filtro)) for filtro in args)
        elif nome == "addinivalue_line" and args and _constante(args[0]) == "filterwarnings":
            amplo = any(_filtro_do_pytest_amplo(_constante(filtro)) for filtro in args[1:])
        elif nome in {"simplefilter", "filterwarnings", "catch_warnings"}:
            acao = _constante(args[0] if args and nome != "catch_warnings" else por_nome.get("action"))
            mensagem = args[1] if nome == "filterwarnings" and len(args) > 1 else por_nome.get("message")
            amplo = _ignora_sem_mensagem(acao, "" if mensagem is None else _constante(mensagem))
        else:
            continue
        if amplo:
            amplos.append((no.lineno, no.end_lineno or no.lineno))
    return amplos


def conferir_motivos(textos: dict[Path, str]) -> list[str]:
    """Rejeita supressão em linha sem motivo, sem o código do que dispensa ou com o motivo onde a ferramenta o lê.

    Em ``tests/``, o filtro que ignora aviso sem dizer a mensagem também precisa de motivo.
    """
    erros: list[str] = []
    for arquivo, texto in textos.items():
        # Linhas que são só um comentário de texto, sem diretiva: servem de motivo à linha de baixo.
        so_texto, com_texto = set(), set()
        for token in comentarios(texto):
            if TEXTO.search(token.string) and not any(nome for _, nome, _ in diretivas(token.string)):
                com_texto.add(token.start[0])
                if token.line.lstrip().startswith("#"):
                    so_texto.add(token.start[0])
            erros.extend(
                f"{arquivo.as_posix()}:{token.start[0]}: {problema} (ex.: # noqa: CÓDIGO - motivo, "
                "# type: ignore[código]  # motivo, # nosec B105  # motivo, ou o motivo num comentário logo acima)"
                for problema in problemas_da_linha(token.string, motivo_acima=token.start[0] - 1 in so_texto)
            )
        if arquivo.parts[0] != "tests":
            continue
        erros.extend(
            f"{arquivo.as_posix()}:{inicio}: filtro de aviso sem mensagem e sem motivo: diga a mensagem que ele "
            "ignora, ou o motivo num comentário na linha ou logo acima"
            for inicio, fim in filtros_de_aviso_amplos(texto)
            if inicio - 1 not in so_texto and not com_texto & set(range(inicio, fim + 1))
        )
    return erros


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
    """Os controles, com uma leitura só de cada arquivo Python."""
    arquivos = arquivos_do_repositorio(raiz)
    textos = {
        arquivo: (raiz / arquivo).read_text(encoding="utf-8", errors="replace")
        for arquivo in arquivos if arquivo.suffix == ".py"
    }
    return (
        conferir_regua(raiz) + conferir_configuracoes(raiz, arquivos) + conferir_diretivas_de_arquivo(textos)
        + conferir_noqa(raiz, textos) + conferir_motivos(textos)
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
        "arquivo inteiro, todo # noqa de src/ na lista de exceções aceitas e toda supressão em linha com motivo.\n",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
