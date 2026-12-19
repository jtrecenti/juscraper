"""A busca do eSAJ tem um laço de janelas, e os ganchos dela vêm por nome de método, e não por texto.

Antes de #1089 fechar a área, o ``cjsg`` e o ``cjpg`` tinham três laços de
janelas (sem ``retomada``, com ela, e o ``count_only``), e o ``_run_search``
achava os ganchos por ``getattr(self, f"_{endpoint}_...")``. Agora a divisão
fica em :mod:`juscraper.courts._esaj.janelas`: :func:`dividir_em_janelas` e
:func:`baixar_janelas`, com e sem ``retomada``, e
:func:`somar_contagens_por_janela`, que o ``count_only`` usa.
"""
from __future__ import annotations

import ast

from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo

JANELAS = {
    "iter_date_windows": [
        "courts/_esaj/janelas.py:_janelas_do_par_completo",
        "courts/_esaj/janelas.py:somar_contagens_por_janela",
    ],
    "juntar_janelas": ["courts/_esaj/janelas.py:baixar_janelas"],
    "chave_da_janela": ["courts/_esaj/janelas.py:baixar_janelas.todas"],
}
"""Onde o eSAJ divide a busca em janelas e percorre cada uma: um lugar para cada."""


def test_um_laco_de_janelas_no_esaj():
    arvores = arvores_do_pacote()
    achados: dict[str, list[str]] = {}
    for rel in sorted(rel for rel in arvores if rel.startswith("courts/_esaj/")):
        for escopo, no, _ in nos_com_escopo(arvores[rel]):
            if (nome := nome_chamado(no)) in JANELAS:
                achados.setdefault(nome or "", []).append(f"{rel}:{escopo}")
    assert {nome: sorted(onde) for nome, onde in achados.items()} == JANELAS, (
        "O eSAJ ganhou outro laço de janelas: divida a busca por dividir_em_janelas e baixe as janelas por "
        "baixar_janelas, em courts/_esaj/janelas.py."
    )


def test_ganchos_do_esaj_nao_vem_por_texto():
    """``getattr`` com nome montado em texto esconde do verificador de tipos o gancho que falta."""
    arvores = arvores_do_pacote()
    por_texto = [
        f"{rel}:{escopo}"
        for rel in sorted(rel for rel in arvores if rel.startswith("courts/_esaj/"))
        for escopo, no, _ in nos_com_escopo(arvores[rel])
        if nome_chamado(no) == "getattr"
        and isinstance(no, ast.Call)
        and len(no.args) > 1
        and isinstance(no.args[1], ast.JoinedStr)
    ]
    assert por_texto == [], "Passe o gancho na BuscaDoEsaj (_busca_cjsg, _busca_cjpg), e não por getattr com f-string."
