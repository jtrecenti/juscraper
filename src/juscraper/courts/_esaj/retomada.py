"""Retomada (``retomada=``) do ``cjsg`` e do ``cjpg`` do eSAJ.

Com ``retomada``, o ``*_download`` do eSAJ passa ao laço comum de páginas,
que grava pelo motor de :mod:`juscraper.utils.pagination.retomada`; a busca
dividida em janelas (``auto_chunk``) grava cada janela na sua parte da pasta
(:func:`~.janelas.baixar_janelas`).
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel

from ...utils.pagination.laco import coleta_completa
from ...utils.pagination.pasta import e_pasta_de_retomada, tabela_da_retomada
from ...utils.pagination.retomada import Retomada, baixar_com_retomada


def baixar_no_esaj(
    inp: BaseModel, *, tribunal: str, metodo: str, baixar: Callable[[Retomada | None], str]
) -> str:
    """O retorno do ``*_download`` do eSAJ: a pasta das páginas, ou a da ``retomada``.

    :func:`~juscraper.utils.pagination.retomada.baixar_com_retomada` abre a
    pasta de ``inp.retomada``, se houver. Com os totais gravados dizendo que
    nenhuma página pedida falta, a busca não é aberta
    (:func:`~juscraper.utils.pagination.laco.coleta_completa`): o eSAJ abre a
    busca antes do laço comum, que sozinho não pediria nada.
    """
    paginas = getattr(inp, "paginas_normalizadas", None)

    def baixar_o_que_falta(retomada: Retomada | None) -> str:
        if retomada is not None and coleta_completa(retomada, paginas, None, tribunal=tribunal):
            return str(retomada.pasta)
        return baixar(retomada)

    return baixar_com_retomada(inp, tribunal=tribunal, metodo=metodo, baixar=baixar_o_que_falta)


def ler_pasta_do_esaj(
    path: str | Path,
    ler_paginas: Callable[[list[Any]], pd.DataFrame],
    sem_retomada: Callable[[str | Path], pd.DataFrame],
    *,
    tribunal: str,
    metodo: str,
) -> pd.DataFrame:
    """A tabela do ``*_parse`` do eSAJ: a pasta de ``retomada`` (com o banco SQLite) ou a das páginas HTML.

    As linhas vêm todas, como as páginas trazem; quem tira as repetidas
    entre janelas é :func:`~.janelas.baixar_janelas`. A pasta de outra coleta
    (``tribunal`` e ``metodo``) é recusada, como em
    :func:`~juscraper.utils.pagination.tabela_da_retomada`.
    """
    if not e_pasta_de_retomada(path):
        return sem_retomada(path)
    return tabela_da_retomada(path, ler_paginas, tribunal=tribunal, metodo=metodo)


__all__ = ["baixar_no_esaj", "ler_pasta_do_esaj"]
