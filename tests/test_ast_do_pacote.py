"""Gate: os gates que varrem ``tests/`` analisam cada arquivo por ``arvore_do_teste``.

``arvore_do_teste`` guarda a árvore por processo; o gate que analisa um
arquivo por conta própria repete o ``ast.parse`` em cada worker do xdist que
outro gate já fez.
"""

import ast
import re
from typing import TypeGuard

import pytest

from tests._ast_do_pacote import Funcao, arvore_do_teste, nome_chamado, nome_de, nomes_em, textos_dos_testes
from tests._tooling import exigir_sem_sobra

# Marcador gate: análise estática, roda no CI só na perna de cobertura (CONTRIBUTING.md, Testes e CI).
pytestmark = pytest.mark.gate

# Arquivos que analisam por conta própria de propósito, com o motivo.
ANALISAM_POR_CONTA_PROPRIA = {
    "_ast_do_pacote.py": "o andaime que guarda as árvores",
    "test_encoding_explicito.py": "analisa também scripts/, fora de tests/",
    "test_imports_entre_testes.py": "o metateste aplica a mesma função a uma pasta temporária",
    "test_integracao_por_endpoint.py": "o metateste aplica a mesma função a uma pasta temporária",
}


def _analisa_leitura(no: ast.AST) -> TypeGuard[ast.Call]:
    """``ast.parse(<...>.read_text(...))`` ou ``ast.parse(open(...).read())``."""
    return (
        isinstance(no, ast.Call)
        and nome_chamado(no) == "parse"
        and bool(no.args)
        and any(nome_de(filho) in {"read_text", "open"} for filho in ast.walk(no.args[0]))
    )


def _parse_por_conta_propria(arvore: ast.Module) -> list[int]:
    """Linhas de ``ast.parse`` sobre a leitura de um arquivo e de trechos que leem ``textos_dos_testes`` e analisam.

    Trecho é cada função e cada comando solto no módulo ou numa classe.
    """
    corpos = [arvore.body] + [no.body for no in ast.walk(arvore) if isinstance(no, ast.ClassDef)]
    trechos: list[ast.stmt] = [no for no in ast.walk(arvore) if isinstance(no, Funcao)]
    trechos += [no for corpo in corpos for no in corpo if not isinstance(no, Funcao | ast.ClassDef)]
    lado_a_lado = {
        trecho.lineno
        for trecho in trechos
        if "textos_dos_testes" in nomes_em(trecho) and any(nome_chamado(no) == "parse" for no in ast.walk(trecho))
    }
    return sorted(lado_a_lado | {no.lineno for no in ast.walk(arvore) if _analisa_leitura(no)})


_CHAMADA_PARSE = re.compile(r"\bparse\s*\(")


def test_gates_dos_testes_analisam_por_arvore_do_teste():
    por_arquivo = {
        rel: linhas
        for rel, texto in textos_dos_testes().items()
        if _CHAMADA_PARSE.search(texto) and (linhas := _parse_por_conta_propria(arvore_do_teste(rel)))
    }
    achados = [
        f"{rel}:{linha}"
        for rel, linhas in por_arquivo.items()
        if rel.rpartition("/")[2] not in ANALISAM_POR_CONTA_PROPRIA
        for linha in linhas
    ]
    assert not achados, (
        "Gate analisa arquivo de tests/ por conta própria; use tests._ast_do_pacote.arvore_do_teste(rel), "
        "guardada por processo, ou nomeie o caso em ANALISAM_POR_CONTA_PROPRIA: " + ", ".join(achados)
    )
    analisam = {rel.rpartition("/")[2] for rel in por_arquivo}
    exigir_sem_sobra("ANALISAM_POR_CONTA_PROPRIA", ANALISAM_POR_CONTA_PROPRIA, analisam)


def test_gate_do_parse_por_conta_propria_ve_cada_forma():
    codigo = '''
def gate():
    return [ast.parse(t) for t in textos_dos_testes().values()]

async def outro():
    for rel, texto in textos_dos_testes().items():
        arvore = ast.parse(texto)

class C:
    ARVORES = {r: ast.parse(t) for r, t in textos_dos_testes().items()}

    def metodo(self):
        return {r: ast.parse(t) for r, t in _ast_do_pacote.textos_dos_testes().items()}

ACHADOS = [ast.parse(t) for t in textos_dos_testes().values()]
ARVORE = ast.parse(Path("x.py").read_text(encoding="utf-8"))
OUTRA = ast.parse(open("x.py", encoding="utf-8").read())

def certo():
    return [arvore_do_teste(rel) for rel in textos_dos_testes()]

def outro_parse():
    return ast.parse("x = 1")
'''
    assert _parse_por_conta_propria(ast.parse(codigo)) == [2, 5, 10, 12, 15, 16, 17]
