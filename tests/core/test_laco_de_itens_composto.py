"""Guarda do laço de itens: estrutura de lote que repete campo de ``LoteDeItens`` compõe-o.

``LoteDeItens`` (``core/failures.py``) é a estrutura do laço de itens comum
(``consultar``, ``falha``, ``sleep_time``, ``encerrar``, ``valido``,
``tabela_do_item``, ``motivo_na_pasta``). A estrutura que acrescenta algo ao
laço (``ColetaPorItem``, ``LoteEmDuasRodadas``) guarda um ``LoteDeItens`` e
declara só o que é dela; refazer esses campos ao lado deles abre de novo a
sobreposição que ``docs/_dev/falhas.md`` > **Estruturas do laço de itens** fechou.
"""

from __future__ import annotations

import ast

from tests._ast_do_pacote import arvores_do_pacote, nos_da_arvore

CAMPOS_DO_LACO = frozenset(
    {"consultar", "falha", "sleep_time", "encerrar", "valido", "tabela_do_item", "motivo_na_pasta"}
)
"""Os campos de ``LoteDeItens``; duas estruturas com dois deles repetem o laço."""

COMPOSTAS = {"ColetaPorItem", "LoteEmDuasRodadas"}


def _campos(classe: ast.ClassDef) -> list[tuple[str, ast.expr]]:
    anotados = [no for no in classe.body if isinstance(no, ast.AnnAssign)]
    return [(no.target.id, no.annotation) for no in anotados if isinstance(no.target, ast.Name)]


def _classes() -> list[tuple[str, ast.ClassDef]]:
    return [
        (rel, no)
        for rel, arvore in arvores_do_pacote().items()
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.ClassDef)
    ]


def test_nenhuma_estrutura_repete_os_campos_do_laco():
    repetem = [
        f"{rel}: {classe.name} declara {sorted(nomes & CAMPOS_DO_LACO)}"
        for rel, classe in _classes()
        if classe.name != "LoteDeItens"
        for nomes in [{nome for nome, _ in _campos(classe)}]
        if len(nomes & CAMPOS_DO_LACO) >= 2
    ]
    assert not repetem, (
        "Estrutura que repete campos de LoteDeItens: guarde um LoteDeItens e declare só o que é dela "
        "(docs/_dev/falhas.md > Estruturas do laço de itens):\n" + "\n".join(repetem)
    )


def test_coleta_por_item_e_lote_em_duas_rodadas_guardam_um_lote_de_itens():
    guardam = {
        classe.name
        for _, classe in _classes()
        if classe.name in COMPOSTAS
        and any(nome == "lote" and "LoteDeItens" in ast.unparse(tipo) for nome, tipo in _campos(classe))
    }
    assert guardam == COMPOSTAS
