"""O que os lotes por item do STM dividem: movimentações, pautas e modais.

Cada lote recebe um id ou uma coleção deles, pede um item por vez pelo laço
comum (``consultar_em_lote``) e devolve uma consulta por item, com a falha no
motivo. O id fora da forma esperada sai ``entrada_invalida``, sem pedido.
"""
from __future__ import annotations

import re
from typing import TypeGuard

MOTIVO_RESPOSTA_VAZIA = "resposta_vazia"
"""Motivo interno da resposta vazia, que só vai para o índice da pasta de ``retomada``.

O portal responde vazio (HTTP 200 sem conteúdo) tanto ao item que não tem o
que trazer (o processo sem movimentação, a sessão sem pauta) quanto a uma falha
passageira. Na tabela, o item sai sem motivo; no índice, o motivo faz a
retomada pedi-lo de novo, porque não é definitivo.
"""

# Os ids da Consulta Judicial Unificada: 32 dígitos hexadecimais; o das sessões do eproc: 30 dígitos.
_ID_DO_PORTAL = re.compile(r"[0-9a-f]{32}")
_ID_SESSAO = re.compile(r"\d{30}")


def id_do_portal_valido(valor: object) -> TypeGuard[str]:
    """Se ``valor`` tem a forma dos ids da Consulta Judicial Unificada (32 dígitos hexadecimais).

    São o ``id_documento`` do ``cjsg`` e o ``id_processo`` de
    ``listar_processos``: os 26.664 acórdãos e os 124.707 processos em papel
    da coleta de 05/12/2026 têm essa forma, em minúsculas. O portal distingue
    maiúsculas: o id de um acórdão escrito em maiúsculas teve o modal
    respondido sem corpo, como o de um id que não existe (07/12/2026).
    """
    return isinstance(valor, str) and _ID_DO_PORTAL.fullmatch(valor) is not None


def id_sessao_valido(valor: object) -> TypeGuard[str]:
    """Se ``valor`` tem a forma do id do eproc (30 dígitos), como a coluna ``id_sessao`` de ``listar_sessoes``."""
    return isinstance(valor, str) and _ID_SESSAO.fullmatch(valor) is not None
