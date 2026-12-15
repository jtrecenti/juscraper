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

from tests._ast_do_pacote import arquivos_dos_testes, arvores_do_pacote

RAIZ = Path(__file__).resolve().parents[1]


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


def _violacoes(arvore: ast.Module) -> list[int]:
    return [no.lineno for no in ast.walk(arvore) if isinstance(no, ast.Call) and _texto_sem_encoding(no)]


def _arvores() -> dict[str, ast.Module]:
    """``{caminho relativo à raiz: árvore}`` de ``src/juscraper``, ``scripts/`` e ``tests/``."""
    arvores = {f"src/juscraper/{rel}": arvore for rel, arvore in arvores_do_pacote().items()}
    arquivos = [(arquivo, f"tests/{rel}") for arquivo, rel in arquivos_dos_testes()]
    arquivos += [(arquivo, f"scripts/{arquivo.name}") for arquivo in sorted((RAIZ / "scripts").glob("*.py"))]
    arvores.update({rel: ast.parse(arquivo.read_text(encoding="utf-8")) for arquivo, rel in arquivos})
    return arvores


def test_texto_em_arquivo_sempre_com_encoding():
    violacoes = [f"{rel}:{linha}" for rel, arvore in _arvores().items() for linha in _violacoes(arvore)]
    assert not violacoes, "Leitura ou escrita de texto sem encoding= (use encoding=\"utf-8\"): " + ", ".join(violacoes)


def test_gate_do_encoding_ve_cada_forma():
    codigo = """
arquivo.read_text()
arquivo.write_text("x")
open(caminho)
open(caminho, "w")
caminho.open(mode="a")
"""
    assert _violacoes(ast.parse(codigo)) == [2, 3, 4, 5, 6]


def test_gate_do_encoding_aceita_binario_e_encoding_dado():
    codigo = """
arquivo.read_text(encoding="utf-8")
open(caminho, "rb")
caminho.open("wb")
os.open(caminho, os.O_RDONLY)
open(caminho, modo)
open(caminho, **opcoes)
"""
    assert _violacoes(ast.parse(codigo)) == []
