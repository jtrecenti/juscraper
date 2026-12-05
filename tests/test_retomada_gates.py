"""Gate da retomada: todo laço comum de ``courts/`` e ``aggregators/`` recebe ``retomada=``.

Regra (CONTRIBUTING > Seleção de páginas > **Retomada (``retomada=``)**): o
método cujo download passa por ``baixar_paginas_pedidas``, ``baixar_com_teto``
ou ``baixar_dividindo_por_data`` aceita ``retomada=`` e a repassa ao laço.
Sem o repasse, o parâmetro entra no schema e não tem efeito: a coleta longa
recomeça do zero sem aviso. O gate reprova a chamada sem o argumento
``retomada=``; as exceções ficam em ``EXCECOES``, com o número de chamadas e
o motivo.

Fragilidade: o gate vê só o argumento escrito na chamada pelo nome; o
``retomada=None`` literal passa. O contrato de retomada de cada tipo de
portal (``tests/<sigla>/test_cjsg_retomada_contract.py``) confere o efeito.
"""
from __future__ import annotations

import ast

from tests._ast_do_pacote import argumento_nomeado, arvores_do_pacote, nome_chamado

PASTAS = ("courts", "aggregators")
LACOS = ("baixar_paginas_pedidas", "baixar_com_teto", "baixar_dividindo_por_data")

# caminho -> (chamadas sem ``retomada=``, motivo)
EXCECOES: dict[str, tuple[int, str]] = {
    "courts/tjmg/download.py": (1, "índice de listas (busca categorizada): fora da retomada comum"),
    "courts/tjpe/download.py": (2, "várias listas por janela (acórdãos e monocráticas): fora da retomada comum"),
    "aggregators/falcao/client.py": (1, "retomada= com a pasta própria do Falcao (JSON por página e manifesto)"),
}


def _sem_retomada(arvore: ast.AST) -> list[int]:
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Call) and nome_chamado(no) in LACOS and argumento_nomeado(no, "retomada") is None
    )


def test_todo_laco_comum_recebe_retomada():
    achados = {
        caminho: linhas
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.split("/", 1)[0] in PASTAS and (linhas := _sem_retomada(arvore))
    }
    divergencias = {
        caminho: f"{len(achados.get(caminho, []))} chamada(s) sem retomada=, esperado {EXCECOES.get(caminho, (0,))[0]}"
        for caminho in sorted(set(achados) | set(EXCECOES))
        if len(achados.get(caminho, [])) != EXCECOES.get(caminho, (0,))[0]
    }
    assert not divergencias, (
        "Laço comum sem retomada=: ligue a retomada no raspador (CONTRIBUTING > Seleção de páginas > "
        f"Retomada) ou registre o motivo em EXCECOES. Divergências: {divergencias}"
    )


def test_o_gate_ve_a_chamada_sem_retomada():
    assert _sem_retomada(ast.parse("baixar_paginas_pedidas(p, b, c)\nbaixar_com_teto(b, p, retomada=r)")) == [1]
