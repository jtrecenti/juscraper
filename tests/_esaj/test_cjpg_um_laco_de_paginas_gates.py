"""Gate do cjpg do eSAJ: um laço de páginas por caminho e uma conferência para todos.

Sem ``retomada``, as passadas percorrem as páginas por ``PassadasDoCjpg._percorrer``; com ``retomada``, pelo laço
comum (``baixar_paginas_pedidas``). A página de captcha recusada em todo caminho fica em
``tests/_esaj/test_cjpg_um_laco_de_paginas.py``.
"""
from __future__ import annotations

from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo

LACOS = {
    "ConferenciaDePaginas": ["courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._percorrer"],
    "paginas_restantes": ["courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._percorrer"],
    "conferir_itens": ["courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._guardar_lida"],
    "baixar_paginas_pedidas": ["courts/_esaj/cjpg_download.py:cjpg_download"],
}
"""Onde o cjpg monta a conferência, percorre as páginas e confere cada uma: um lugar para cada."""


def test_um_laco_de_paginas_e_uma_conferencia_no_cjpg():
    arvores = arvores_do_pacote()
    achados: dict[str, list[str]] = {}
    for rel in sorted(rel for rel in arvores if rel.startswith("courts/_esaj/cjpg")):
        for escopo, no, _ in nos_com_escopo(arvores[rel]):
            if (nome := nome_chamado(no)) in {*LACOS, "conferir"}:
                achados.setdefault(nome or "", []).append(f"{rel}:{escopo}")
    assert achados == LACOS, (
        "O cjpg ganhou outro laço de páginas ou outra conferência: passe as páginas por "
        "PassadasDoCjpg._percorrer (sem retomada) ou pelo laço comum (com retomada), conferidas por ITENS_DO_CJPG."
    )
