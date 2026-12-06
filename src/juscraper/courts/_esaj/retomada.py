"""Retomada (``retomada=``) do ``cjsg`` e do ``cjpg`` do eSAJ.

Com ``retomada``, o ``*_download`` do eSAJ passa ao laço comum de páginas,
que grava pelo motor de :mod:`juscraper.utils.pagination.retomada`; a busca
dividida em janelas (``auto_chunk``) grava cada janela na sua parte da pasta.
"""
from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pandas as pd
from pydantic import BaseModel

from ...utils.pagination.laco import coleta_completa
from ...utils.pagination.retomada import MANIFESTO, Retomada, baixar_com_retomada, chave_da_janela, tabela_da_retomada

# A parte da pasta de retomada da janela que o auto-chunk (``run_auto_chunk``) baixa
# (:class:`JanelasNaRetomada`): o ``*_download`` da janela grava nela, e não abre a pasta
# de novo (:func:`baixar_no_esaj`).
_PARTE_DA_JANELA: ContextVar[Retomada | None] = ContextVar("_PARTE_DA_JANELA", default=None)


def baixar_no_esaj(
    inp: BaseModel, *, tribunal: str, metodo: str, baixar: Callable[[Retomada | None], str]
) -> str:
    """O retorno do ``*_download`` do eSAJ: a pasta das páginas, ou a da ``retomada``.

    Na janela que :class:`JanelasNaRetomada` baixa, ``baixar`` grava na
    parte dela da pasta já aberta; fora dela, :func:`baixar_com_retomada`
    abre a pasta de ``inp.retomada``, se houver.
    """
    parte = _PARTE_DA_JANELA.get()
    if parte is not None:
        return baixar(parte)
    return cast(str, baixar_com_retomada(inp, tribunal=tribunal, metodo=metodo, baixar=baixar))


def ler_pasta_do_esaj(
    path: str | Path, ler_paginas: Callable[[list[Any]], pd.DataFrame], chave: str
) -> pd.DataFrame | None:
    """A tabela da pasta de ``retomada`` do cjsg ou do cjpg; ``None`` se ``path`` é a pasta das páginas HTML.

    Como a divisão em janelas sem retomada (:func:`~juscraper.utils.params.run_chunked_search`), a
    linha repetida pela ``chave`` (de outra janela) sai, e fica a primeira.
    A linha sem a ``chave`` fica sempre.
    """
    if not (Path(path) / MANIFESTO).is_file():
        return None
    tabela = tabela_da_retomada(str(path), ler_paginas)
    if chave not in tabela.columns:
        return tabela
    repetida = tabela[chave].notna() & tabela.duplicated(subset=[chave], keep="first")
    return tabela[~repetida].reset_index(drop=True)


@dataclass(frozen=True)
class JanelasNaRetomada:
    """A busca dividida em janelas com ``retomada``: cada janela grava na sua parte da pasta.

    A pasta guarda a busca inteira (o intervalo pedido, com o fim aberto da
    primeira sessão); a retomada não pede a janela completa, e a falha numa
    janela para a coleta com o que está na pasta
    (:class:`~juscraper.core.exceptions.ColetaParcialError`).

    Attributes:
        tribunal: Sigla, para as mensagens.
        metodo: ``"cjsg"`` ou ``"cjpg"``.
        download: O ``*_download`` do endpoint.
        parse: O ``*_parse`` do endpoint, que lê a pasta.
    """

    tribunal: str
    metodo: str
    download: Callable[..., str]
    parse: Callable[[str], pd.DataFrame]

    def baixar(
        self, inp: BaseModel, janelas: list[tuple[str | None, str | None]], chamada: dict[str, Any]
    ) -> pd.DataFrame:
        """Baixa cada janela, com ``chamada`` (os filtros sem as datas de julgamento), e lê a pasta."""

        def todas(retomada: Retomada | None) -> str:
            if retomada is None:
                raise TypeError("JanelasNaRetomada: a busca não tem 'retomada'.")
            for inicio, fim in janelas:
                parte = retomada.parte(chave_da_janela(inicio, fim))
                if coleta_completa(parte, None, None, tribunal=self.tribunal):
                    continue
                token = _PARTE_DA_JANELA.set(parte)
                try:
                    self.download(paginas=None, data_julgamento_inicio=inicio, data_julgamento_fim=fim, **chamada)
                finally:
                    _PARTE_DA_JANELA.reset(token)
            return str(retomada.pasta)

        return self.parse(baixar_no_esaj(inp, tribunal=self.tribunal, metodo=self.metodo, baixar=todas))


__all__ = ["JanelasNaRetomada", "baixar_no_esaj", "ler_pasta_do_esaj"]
