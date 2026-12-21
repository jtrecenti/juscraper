"""A busca do eSAJ tem um laço de janelas, validação única por chamada e ganchos por nome de método.

Antes de #1089 fechar a área, o ``cjsg`` e o ``cjpg`` tinham três laços de
janelas (sem ``retomada``, com ela, e o ``count_only``), e o ``_run_search``
achava os ganchos por ``getattr(self, f"_{endpoint}_...")``. Agora a divisão
fica em :mod:`juscraper.courts._esaj.janelas`: :func:`dividir_em_janelas`
valida a busca uma única vez (também com uma janela só ou ``count_only=True``),
:func:`validar_intervalo_do_esaj` decide as janelas, :func:`baixar_janelas`
baixa cada janela (com e sem ``retomada``) e :func:`somar_contagens_por_janela`
soma as contagens. No TJSP com ``fonte="ambos"``, a entrada validada em
``_entrada_por_fonte`` vai direto às duas fontes sem nova validação.
"""
from __future__ import annotations

import ast

from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo

JANELAS = {
    "iter_date_windows": ["courts/_esaj/janelas.py:validar_intervalo_do_esaj"],
    "juntar_janelas": ["courts/_esaj/janelas.py:baixar_janelas"],
    "chave_da_janela": ["courts/_esaj/janelas.py:baixar_janelas.todas"],
}
"""Onde o eSAJ divide a busca em janelas e percorre cada uma: um lugar para cada."""

VALIDACOES_DA_BUSCA = [
    "courts/_esaj/base.py:EsajSearchScraper._cjsg_download",
    "courts/_esaj/cjpg.py:EsajCjpgScraper._cjpg_download",
    "courts/_esaj/janelas.py:dividir_em_janelas",
    "courts/tjsp/eproc/raspador.py:EprocTJSPMixin._entrada_por_fonte",
]
"""Os únicos pontos em ``_esaj/`` e ``tjsp/`` que rodam ``apply_input_pipeline_search``."""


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


def test_validacao_unica_da_busca_do_esaj():
    """``apply_input_pipeline_search`` roda uma vez por chamada: na busca, no download direto ou em ``fonte``."""
    arvores = arvores_do_pacote()
    achados = sorted(
        f"{rel}:{escopo}"
        for rel in arvores
        if rel.startswith(("courts/_esaj/", "courts/tjsp/"))
        for escopo, no, _ in nos_com_escopo(arvores[rel])
        if nome_chamado(no) == "apply_input_pipeline_search"
    )
    assert achados == VALIDACOES_DA_BUSCA, (
        "A busca do eSAJ ganhou outro ponto de validação: valide uma vez por chamada em dividir_em_janelas "
        "(ou em _entrada_por_fonte no TJSP) e passe a entrada validada adiante."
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
