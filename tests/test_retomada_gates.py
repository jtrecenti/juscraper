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

O parcial do ``ColetaParcialError`` se ajusta por ``ajustar_resultado``:
``erro.resultado = f(erro.resultado)`` leria a pasta da retomada antes do
acesso (``test_parcial_se_ajusta_sem_ler``).

Fragilidade: o gate vê só o argumento escrito na chamada pelo nome; o
``retomada=None`` literal passa. O do parcial vê só a atribuição simples
(``x.resultado = ...``): ``setattr`` e a atribuição anotada passam. O contrato de retomada de cada tipo de
portal (``tests/<sigla>/test_cjsg_retomada_contract.py``) confere o efeito.
"""
from __future__ import annotations

import ast
from collections.abc import Callable

from tests._ast_do_pacote import argumento_nomeado, arvores_do_pacote, nome_chamado

PASTAS = ("courts", "aggregators")
LACOS = ("baixar_paginas_pedidas", "baixar_com_teto", "baixar_dividindo_por_data")
ABERTURA_A_MAO = ("abrir_retomada", "Retomada")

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


def _achados(regra: Callable[[ast.AST], list[int]], pastas: tuple[str, ...] = PASTAS) -> dict[str, list[int]]:
    """``{caminho: linhas}`` dos arquivos de ``pastas`` em que ``regra`` acha algo."""
    return {
        caminho: linhas
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.split("/", 1)[0] in pastas and (linhas := regra(arvore))
    }


def test_todo_laco_comum_recebe_retomada():
    achados = _achados(_sem_retomada)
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
    achados = _achados(_abre_a_pasta_a_mao)
    assert not achados, (
        "Raspador abre a pasta de retomada à mão: use baixar_com_retomada(inp, tribunal=..., metodo=..., "
        f"baixar=lambda retomada: ...), que devolve as páginas ou a pasta (CONTRIBUTING > Retomada). {achados}"
    )


def test_o_gate_ve_a_abertura_a_mao():
    codigo = "with abrir_retomada(inp, tribunal='X', metodo='cjsg') as r:\n    pass\nbaixar_com_retomada(inp)"
    assert _abre_a_pasta_a_mao(ast.parse(codigo)) == [1]


def _resultado_lido_para_atribuir(arvore: ast.AST) -> list[int]:
    """Linhas de ``x.resultado = ...`` cujo valor lê algum ``.resultado``."""
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Assign)
        and any(isinstance(alvo, ast.Attribute) and alvo.attr == "resultado" for alvo in no.targets)
        and any(isinstance(lido, ast.Attribute) and lido.attr == "resultado" for lido in ast.walk(no.value))
    )


def test_parcial_se_ajusta_sem_ler():
    achados = _achados(_resultado_lido_para_atribuir, ("core", "courts", "aggregators", "utils"))
    achados.pop("core/exceptions.py", None)  # o próprio ajustar_resultado, com o valor já lido
    assert not achados, (
        "Ajuste do parcial que lê .resultado antes do acesso: use erro.ajustar_resultado(f), que espera a "
        f"leitura da pasta de retomada (CONTRIBUTING > Retomada > Coleta parcial). {achados}"
    )


def test_o_gate_ve_o_ajuste_que_le():
    codigo = "e.resultado = f(e.resultado)\ne.resultado = pd.concat(frames)\ne.ajustar_resultado(f)"
    assert _resultado_lido_para_atribuir(ast.parse(codigo)) == [1]
