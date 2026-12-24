"""Gate do item recusado: o motivo ``entrada_invalida`` só sai do laço comum, salvo quando a fonte recusa o valor.

O item que não dá para consultar é recusado pelo laço comum (``valido=``), antes da consulta; o comportamento
(sem pedido, sem espera e o vazio no aviso) fica em ``tests/test_item_recusado_sem_consulta.py``.
"""
from __future__ import annotations

import ast

from tests._ast_do_pacote import arvores_do_pacote, nos_da_arvore
from tests._tooling import exigir_sem_sobra

# Módulo -> motivo. Só entra o caso em que a própria fonte responde que o valor é inválido.
RECUSADO_PELA_FONTE = {
    "aggregators/jusbr/download.py": "a API responde 400 ao id de documento fora do formato, que só ela conhece",
}


def _motivo_entrada_invalida(arvore: ast.Module) -> list[int]:
    """Linhas que escrevem o motivo ``entrada_invalida``: a constante (nome ou atributo) ou o literal."""
    return [
        no.lineno
        for no in nos_da_arvore(arvore)
        if (isinstance(no, ast.Name) and no.id == "MOTIVO_ENTRADA_INVALIDA")
        or (isinstance(no, ast.Attribute) and no.attr == "MOTIVO_ENTRADA_INVALIDA")
        or (isinstance(no, ast.Constant) and no.value == "entrada_invalida")
    ]


def test_entrada_invalida_so_pelo_laco_comum():
    """O motivo ``entrada_invalida`` só sai do ``valido=`` do laço comum (``utils/consulta_em_lote.py``).

    A consulta que devolvia o motivo por conta própria ficava dentro da espera
    de ``sleep_time`` (STM, PDPJ) e repetia a conferência em cada raspador. A
    conferência de uma linha no método público de um item levanta
    ``EntradaInvalidaError``, cujo motivo é o de ``core/failures.py``, onde a constante se define.
    Os módulos de ``RECUSADO_PELA_FONTE`` leem a recusa na resposta, que nenhum ``valido=`` anteciparia.
    """
    achados = {
        modulo: linhas
        for modulo, arvore in arvores_do_pacote().items()
        if modulo not in {"core/failures.py", "utils/consulta_em_lote.py"}
        and (linhas := _motivo_entrada_invalida(arvore))
    }
    fora = {modulo: linhas for modulo, linhas in achados.items() if modulo not in RECUSADO_PELA_FONTE}
    assert not fora, f"Motivo entrada_invalida escrito fora do laço comum: {fora}"
    exigir_sem_sobra("RECUSADO_PELA_FONTE", RECUSADO_PELA_FONTE, achados)


def test_gate_da_entrada_invalida_ve_cada_forma():
    """O gate acha a constante importada, a do módulo e o literal, mas não o texto que só a cita."""
    codigo = '''
motivo = MOTIVO_ENTRADA_INVALIDA
motivo = failures.MOTIVO_ENTRADA_INVALIDA
motivo = "entrada_invalida"
texto = "o item sai entrada_invalida, sem pedido"
'''
    assert _motivo_entrada_invalida(ast.parse(codigo)) == [2, 3, 4]
