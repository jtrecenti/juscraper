"""Gates da área STM, que leem o fonte: o caminho único dos pedidos e o motivo comum da resposta vazia.

As regras de comportamento de todos os métodos ficam em ``tests/stm/test_area_guardas.py``.
"""
from __future__ import annotations

import ast
from collections.abc import Iterator

from tests._ast_do_pacote import arvores_do_pacote, nos_com_escopo, nos_da_arvore

_PACOTE_STM = "courts/stm/"

# Funções que fazem o pedido HTTP, uma por destino: a Consulta Judicial Unificada (atrás do WAF), o eproc de
# 2º grau (JSON do DataTables) e o PDF do inteiro teor (binário, fora de ``baixar_pagina``; o ``pedir`` que
# ``core.download.baixar_arquivo`` chama).
_QUEM_PEDE = {
    ("download.py", "baixar_pagina"),
    ("sessoes_download.py", "pedir_datatables"),
    ("client.py", "STMScraper.baixar_inteiro_teor.pedir"),
}


def _modulos_do_stm() -> Iterator[tuple[str, ast.Module]]:
    """``(nome do arquivo, árvore)`` de cada módulo de ``courts/stm/``, das árvores já lidas do pacote."""
    for rel, arvore in arvores_do_pacote().items():
        if rel.startswith(_PACOTE_STM):
            yield rel.removeprefix(_PACOTE_STM), arvore


_VERBOS = {"request", "get", "post", "put", "head"}


def _pede(chamada: ast.Call) -> bool:
    """Se a chamada faz um pedido HTTP: ``request_fn``, ``*._request_with_retry``, ``requests.<verbo>`` ou a sessão."""
    alvo = chamada.func
    if isinstance(alvo, ast.Name):
        return alvo.id == "request_fn"
    if not isinstance(alvo, ast.Attribute):
        return False
    dono = ast.unparse(alvo.value)
    da_sessao = alvo.attr in _VERBOS and (dono == "requests" or dono.endswith("session"))
    return alvo.attr == "_request_with_retry" or da_sessao


def _chamadas_http(arvore: ast.AST) -> Iterator[tuple[str, int]]:
    """``(escopo qualificado, linha)`` de cada chamada que faz pedido HTTP (:func:`_pede`)."""
    for escopo, no, _ in nos_com_escopo(arvore):
        if isinstance(no, ast.Call) and _pede(no):
            yield escopo, no.lineno


def test_gate_de_pedidos_reconhece_cada_forma_de_pedir():
    """O gate abaixo pega o ``request_fn``, o ``_request_with_retry`` do client, o ``requests`` e a sessão."""
    codigo = (
        "def f(self, request_fn):\n"
        "    request_fn('GET', 'x')\n"
        "    self._request_with_retry('GET', 'x')\n"
        "    self.session.get('x')\n"
        "    requests.post('x')\n"
        "    dados.get('chave')\n"
    )
    assert list(_chamadas_http(ast.parse(codigo))) == [("f", 2), ("f", 3), ("f", 4), ("f", 5)]


def test_todo_pedido_do_stm_passa_pelas_funcoes_de_pedido():
    """Cada pedido HTTP do STM sai de ``baixar_pagina``, de ``pedir_datatables`` ou do PDF do inteiro teor.

    O WAF, o UTF-8 e a política de novas tentativas ficam num lugar só: um
    pedido novo ao portal vai por ``baixar_pagina``, e não por um
    ``request_fn(...)`` próprio.
    """
    fora = [
        f"{nome}:{linha} em {escopo}"
        for nome, arvore in _modulos_do_stm()
        for escopo, linha in _chamadas_http(arvore)
        if (nome, escopo) not in _QUEM_PEDE
    ]
    assert not fora, (
        "Pedido HTTP fora das funções de pedido do STM (``baixar_pagina``, ``pedir_datatables`` e o ``pedir`` de "
        f"``baixar_inteiro_teor``): {fora}"
    )


def test_resposta_vazia_so_tem_o_motivo_comum():
    """O texto ``"resposta_vazia"`` só aparece em ``stm/lote.py``: os lotes usam ``MOTIVO_RESPOSTA_VAZIA`` de lá."""
    literais = [
        f"{nome}:{no.lineno}"
        for nome, arvore in _modulos_do_stm()
        if nome != "lote.py"
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Constant) and no.value == "resposta_vazia"
    ]
    assert not literais, f"Motivo de resposta vazia escrito fora de stm/lote.py: {literais}"
