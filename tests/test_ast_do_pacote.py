"""Gate: os gates que varrem ``tests/`` analisam cada arquivo por ``arvore_do_teste``.

``arvore_do_teste`` guarda a árvore por processo; um gate que lê
``textos_dos_testes()`` e faz o próprio ``ast.parse`` analisa a suíte de novo
em cada worker do xdist.
"""

import ast

from tests._ast_do_pacote import arvore_do_teste, nome_chamado, nomes_em, textos_dos_testes

ANDAIME = "_ast_do_pacote.py"


def _parse_ao_lado_dos_textos(arvore: ast.Module) -> list[int]:
    """Linhas das funções (ou comandos de módulo e de classe) que leem ``textos_dos_testes`` e chamam ``ast.parse``."""
    definicoes = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    corpos = [arvore.body] + [no.body for no in ast.walk(arvore) if isinstance(no, ast.ClassDef)]
    trechos: list[ast.stmt] = [no for no in ast.walk(arvore) if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef)]
    trechos += [no for corpo in corpos for no in corpo if not isinstance(no, definicoes)]
    return sorted(
        trecho.lineno
        for trecho in trechos
        if "textos_dos_testes" in nomes_em(trecho) and any(nome_chamado(no) == "parse" for no in ast.walk(trecho))
    )


def test_gates_dos_testes_analisam_por_arvore_do_teste():
    achados = [
        f"{rel}:{linha}"
        for rel, texto in textos_dos_testes().items()
        if rel != ANDAIME and "textos_dos_testes" in texto
        for linha in _parse_ao_lado_dos_textos(arvore_do_teste(rel))
    ]
    assert not achados, (
        "Gate lê textos_dos_testes() e analisa o arquivo por conta própria; use "
        "tests._ast_do_pacote.arvore_do_teste(rel), guardada por processo: " + ", ".join(achados)
    )


def test_gate_do_parse_ao_lado_dos_textos_ve_cada_forma():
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

def certo():
    return [arvore_do_teste(rel) for rel in textos_dos_testes()]

def outro_parse():
    return ast.parse("x = 1")
'''
    assert _parse_ao_lado_dos_textos(ast.parse(codigo)) == [2, 5, 10, 12, 15]
