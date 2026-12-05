"""Gate da retomada: todo laço comum de ``courts/`` e ``aggregators/`` recebe ``retomada=``.

Regra (CONTRIBUTING > Seleção de páginas > **Retomada (``retomada=``)**): o
método cujo download passa por ``baixar_paginas_pedidas``, ``baixar_com_teto``
ou ``baixar_dividindo_por_data`` aceita ``retomada=`` e a repassa ao laço.
Sem o repasse, o parâmetro entra no schema e não tem efeito: a coleta longa
recomeça do zero sem aviso. O gate reprova a chamada sem o argumento
``retomada=``; as exceções ficam em ``EXCECOES``, com o número de chamadas e
o motivo.

A pasta se abre por ``baixar_com_retomada``, que devolve as páginas ou a
pasta: ``abrir_retomada`` e ``Retomada(...)`` à mão num raspador reprovam
(``test_a_pasta_se_abre_pelo_helper``), para o bloco de abrir, baixar e
devolver ``retomada.caminho`` não voltar a se repetir em cada ``*_download``.

Fragilidade: o gate vê só o argumento escrito na chamada pelo nome; o
``retomada=None`` literal passa. O contrato de retomada de cada tipo de
portal (``tests/<sigla>/test_cjsg_retomada_contract.py``) confere o efeito.
"""
from __future__ import annotations

import ast

from tests._ast_do_pacote import argumento_nomeado, arvores_do_pacote, nome_chamado

PASTAS = ("courts", "aggregators")
LACOS = ("baixar_paginas_pedidas", "baixar_com_teto", "baixar_dividindo_por_data")
ABERTURA_A_MAO = ("abrir_retomada", "Retomada")

# caminho -> (chamadas sem ``retomada=``, motivo)
EXCECOES: dict[str, tuple[int, str]] = {
    "courts/tjmg/download.py": (1, "índice de listas (busca categorizada): fora da retomada comum"),
    "courts/tjpe/download.py": (2, "várias listas por janela (acórdãos e monocráticas): fora da retomada comum"),
    "aggregators/falcao/client.py": (1, "checkpoint próprio (checkpoint_dir/resume)"),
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


def _abre_a_pasta_a_mao(arvore: ast.AST) -> list[int]:
    chamadas = (no for no in ast.walk(arvore) if isinstance(no, ast.Call))
    return sorted(no.lineno for no in chamadas if nome_chamado(no) in ABERTURA_A_MAO)


def test_a_pasta_se_abre_pelo_helper():
    achados = {
        caminho: linhas
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.split("/", 1)[0] in PASTAS and (linhas := _abre_a_pasta_a_mao(arvore))
    }
    assert not achados, (
        "Raspador abre a pasta de retomada à mão: use baixar_com_retomada(inp, tribunal=..., metodo=..., "
        f"baixar=lambda retomada: ...), que devolve as páginas ou a pasta (CONTRIBUTING > Retomada). {achados}"
    )


def test_o_gate_ve_a_abertura_a_mao():
    codigo = "with abrir_retomada(inp, tribunal='X', metodo='cjsg') as r:\n    pass\nbaixar_com_retomada(inp)"
    assert _abre_a_pasta_a_mao(ast.parse(codigo)) == [1]
