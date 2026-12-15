"""Gate: leitura e escrita de texto em arquivo dizem o ``encoding``, em ``src/``, ``scripts/`` e ``tests/``.

Sem ``encoding``, o Python usa a codificação do sistema, que no Windows é a
página de código (cp1252): o UTF-8 dos samples e do código sai trocado ou
derruba a leitura com ``UnicodeDecodeError`` (CONTRIBUTING.md > **Tests** >
**CI da suíte offline**). A regra ``PLW1514`` do Ruff só vê a chamada cujo
objeto ela sabe que é um ``Path``, e deixou passar o ``arquivo.read_text()`` de
um ``rglob``; o gate confere pelo nome do método.
"""

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PASTAS = ("src", "scripts", "tests")


def _modo(chamada: ast.Call, posicao: int) -> object:
    """O modo de abertura passado à chamada, ``"r"`` quando omitido; ``None`` se não for literal."""
    for argumento in chamada.keywords:
        if argumento.arg == "mode":
            return argumento.value.value if isinstance(argumento.value, ast.Constant) else None
    if len(chamada.args) > posicao:
        valor = chamada.args[posicao]
        return valor.value if isinstance(valor, ast.Constant) else None
    return "r"


def _texto_sem_encoding(no: ast.Call) -> bool:
    """``read_text``, ``write_text``, ``open`` e ``Path.open`` em modo texto, sem ``encoding``."""
    if any(argumento.arg in {"encoding", None} for argumento in no.keywords):
        return False
    funcao = no.func
    if isinstance(funcao, ast.Attribute) and funcao.attr in {"read_text", "write_text"}:
        return True
    if isinstance(funcao, ast.Name) and funcao.id == "open":
        modo = _modo(no, 1)
    elif isinstance(funcao, ast.Attribute) and funcao.attr == "open" and ast.unparse(funcao.value) != "os":
        modo = _modo(no, 0)
    else:
        return False
    return isinstance(modo, str) and "b" not in modo


def _violacoes(codigo: str) -> list[int]:
    return [no.lineno for no in ast.walk(ast.parse(codigo)) if isinstance(no, ast.Call) and _texto_sem_encoding(no)]


def test_texto_em_arquivo_sempre_com_encoding():
    violacoes = [
        f"{arquivo.relative_to(RAIZ).as_posix()}:{linha}"
        for pasta in PASTAS
        for arquivo in sorted((RAIZ / pasta).rglob("*.py"))
        if "samples" not in arquivo.parts
        for linha in _violacoes(arquivo.read_text(encoding="utf-8"))
    ]
    assert not violacoes, "Leitura ou escrita de texto sem encoding= (use encoding=\"utf-8\"): " + ", ".join(violacoes)


def test_gate_do_encoding_ve_cada_forma():
    codigo = """
arquivo.read_text()
arquivo.write_text("x")
open(caminho)
open(caminho, "w")
caminho.open(mode="a")
"""
    assert _violacoes(codigo) == [2, 3, 4, 5, 6]


def test_gate_do_encoding_aceita_binario_e_encoding_dado():
    codigo = """
arquivo.read_text(encoding="utf-8")
open(caminho, "rb")
caminho.open("wb")
os.open(caminho, os.O_RDONLY)
open(caminho, modo)
open(caminho, **opcoes)
"""
    assert _violacoes(codigo) == []
