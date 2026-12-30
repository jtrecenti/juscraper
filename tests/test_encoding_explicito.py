"""Gate: texto lido ou gravado em arquivo ou subprocesso diz o ``encoding``, em ``src/``, ``scripts/`` e ``tests/``.

Sem ``encoding``, o Python usa a codificação do sistema, que no Windows é a
página de código (cp1252): o UTF-8 dos samples e do código sai trocado ou
derruba a leitura com ``UnicodeDecodeError`` (a perna do Windows do CI pega isso). A regra ``PLW1514`` do Ruff só
vê a chamada cujo objeto ela sabe que é um ``Path``, e deixou passar o ``arquivo.read_text()`` de
um ``rglob``; o gate confere pelo nome do método. No ``subprocess`` com
``text=True``, a saída do Git, do Ruff e do Quarto, em UTF-8, também seria
lida como cp1252; o Python que os testes abrem escreve em UTF-8 pelo
``PYTHONIOENCODING`` do ``tests/conftest.py``.
"""

import ast
from pathlib import Path

import pytest

from tests._ast_do_pacote import (
    argumento_nomeado,
    arvore_do_teste,
    arvores_do_pacote_com,
    nos_da_arvore,
    textos_dos_testes,
)

# Marcador gate: análise estática, roda no CI só na perna de cobertura (CONTRIBUTING.md, Testes e CI). O defeito
# que ele barra é do Windows, mas a análise dá o mesmo resultado no Linux.
pytestmark = pytest.mark.gate

RAIZ = Path(__file__).resolve().parents[1]


# Posição do ``encoding`` e do modo em cada chamada, para o que vem posicional.
POSICAO_DO_ENCODING = {"read_text": 0, "write_text": 1, "open": 3, "Path.open": 2}
POSICAO_DO_MODO = {"open": 1, "Path.open": 0}
MODULOS_SEM_ENCODING: dict[str, str] = {
    "os": "os.open devolve um descritor de arquivo, sem texto",
    "gzip": "gzip.open abre em bytes por padrão (mode='rb')",
    "bz2": "bz2.open abre em bytes por padrão (mode='rb')",
    "lzma": "lzma.open abre em bytes por padrão (mode='rb')",
    "zipfile": "ZipFile.open devolve bytes e não aceita encoding",
    "zipfile.ZipFile": "o mesmo ZipFile.open, com o zip já aberto passado como argumento",
    "tarfile": "tarfile.open abre o pacote, não um arquivo de texto",
    "webbrowser": "webbrowser.open abre uma URL no navegador, não lê arquivo",
}
"""Módulos cujo ``open`` não lê nem grava texto por padrão -> motivo."""
SUBPROCESSO = {"run", "check_output", "Popen"}
_PISTAS = ("open", "read_text", "write_text", "subprocess")


def _modo(chamada: ast.Call, posicao: int) -> object:
    """O modo de abertura passado à chamada, ``"r"`` quando omitido; ``None`` se não for literal."""
    valor = argumento_nomeado(chamada, "mode")
    if valor is None and len(chamada.args) > posicao:
        valor = chamada.args[posicao]
    if valor is None:
        return "r"
    return valor.value if isinstance(valor, ast.Constant) else None


def _tipo(chamada: ast.Call) -> str | None:
    """Que leitura ou escrita de texto a chamada é, pelo nome; ``None`` se não for uma."""
    funcao = chamada.func
    if isinstance(funcao, ast.Name) and funcao.id == "open":
        return "open"
    if not isinstance(funcao, ast.Attribute):
        return None
    if funcao.attr in {"read_text", "write_text"}:
        return funcao.attr
    if funcao.attr == "open":
        dono = funcao.value.id if isinstance(funcao.value, ast.Name) else ast.unparse(funcao.value)
        if dono not in MODULOS_SEM_ENCODING:
            return "Path.open"
    if funcao.attr in SUBPROCESSO and isinstance(funcao.value, ast.Name) and funcao.value.id == "subprocess":
        return "subprocess"
    return None


def _texto_sem_encoding(no: ast.Call) -> bool:
    """Leitura ou escrita de texto em arquivo ou subprocesso sem ``encoding``."""
    tipo = _tipo(no)
    nomeados = {argumento.arg for argumento in no.keywords}
    if tipo is None or nomeados & {"encoding", None}:
        return False
    if tipo == "subprocess":
        # Sem ``text=True``, a saída vem em bytes.
        return bool(nomeados & {"text", "universal_newlines"})
    if len(no.args) > POSICAO_DO_ENCODING[tipo]:
        return False
    if tipo in POSICAO_DO_MODO:
        modo = _modo(no, POSICAO_DO_MODO[tipo])
        return isinstance(modo, str) and "b" not in modo
    return True


def _violacoes(arvore: ast.Module) -> list[int]:
    return [no.lineno for no in nos_da_arvore(arvore) if isinstance(no, ast.Call) and _texto_sem_encoding(no)]


def _arvores() -> dict[str, ast.Module]:
    """``{caminho relativo à raiz: árvore}`` de ``scripts/`` e do que traz pista em ``src/juscraper`` e ``tests/``."""
    arvores = {f"src/juscraper/{rel}": arvore for rel, arvore in arvores_do_pacote_com(*_PISTAS).items()}
    arvores.update(
        {
            f"tests/{rel}": arvore_do_teste(rel)
            for rel, texto in textos_dos_testes().items()
            if any(pista in texto for pista in _PISTAS)
        }
    )
    arvores.update(
        {
            f"scripts/{arquivo.name}": ast.parse(arquivo.read_text(encoding="utf-8"))
            for arquivo in sorted((RAIZ / "scripts").glob("*.py"))
        }
    )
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
subprocess.run(comando, capture_output=True, text=True)
"""
    assert _violacoes(ast.parse(codigo)) == [2, 3, 4, 5, 6, 7]


def test_gate_do_encoding_aceita_binario_e_encoding_dado():
    codigo = """
arquivo.read_text(encoding="utf-8")
open(caminho, "rb")
caminho.open("wb")
os.open(caminho, os.O_RDONLY)
open(caminho, modo)
open(caminho, **opcoes)
open(caminho, "r", -1, "utf-8")
arquivo.read_text("utf-8")
gzip.open(caminho)
zipfile.open(caminho)
subprocess.run(comando, capture_output=True)
subprocess.run(comando, text=True, encoding="utf-8")
"""
    assert _violacoes(ast.parse(codigo)) == []
