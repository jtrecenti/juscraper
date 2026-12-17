"""Retomada (``retomada=``) do ``cjsg`` e do ``cjpg`` do eSAJ.

Com ``retomada``, o ``*_download`` do eSAJ passa ao laço comum de páginas,
que grava pelo motor de :mod:`juscraper.utils.pagination.retomada`; a busca
dividida em janelas (``auto_chunk``) grava cada janela na sua parte da pasta.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pandas as pd
from pydantic import BaseModel

from ...core.exceptions import ColetaParcialError
from ...utils.pagination.chaves import chave_da_janela
from ...utils.pagination.laco import coleta_completa
from ...utils.pagination.retomada import (
    Retomada,
    baixar_com_retomada,
    e_pasta_de_retomada,
    tabela_da_retomada,
)
from ...utils.params import sem_repetidos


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

    return cast(str, baixar_com_retomada(inp, tribunal=tribunal, metodo=metodo, baixar=baixar_o_que_falta))


def ler_pasta_do_esaj(
    path: str | Path,
    ler_paginas: Callable[[list[Any]], pd.DataFrame],
    sem_retomada: Callable[[str | Path], pd.DataFrame],
    *,
    tribunal: str,
    metodo: str,
) -> pd.DataFrame:
    """A tabela do ``*_parse`` do eSAJ: a pasta de ``retomada`` (com o manifesto) ou a das páginas HTML.

    As linhas vêm todas, como as páginas trazem; quem tira as repetidas
    entre janelas é :class:`JanelasNaRetomada`. A pasta de outra coleta
    (``tribunal`` e ``metodo``) é recusada, como em
    :func:`~juscraper.utils.pagination.retomada.tabela_da_retomada`.
    """
    if not e_pasta_de_retomada(path):
        return sem_retomada(path)
    return tabela_da_retomada(str(path), ler_paginas, tribunal=tribunal, metodo=metodo)


@dataclass(frozen=True)
class JanelasNaRetomada:
    """A busca dividida em janelas com ``retomada``: cada janela grava na sua parte da pasta.

    A pasta guarda a busca inteira (o intervalo pedido, com o fim aberto da
    primeira sessão); a retomada não pede a janela completa, e a falha numa
    janela para a coleta com o que está na pasta
    (:class:`~juscraper.core.exceptions.ColetaParcialError`). Como na divisão
    sem retomada (:func:`~juscraper.utils.params.run_chunked_search`), a
    linha repetida pela ``dedup_key`` (de outra janela) sai, no resultado e
    no parcial do erro.

    Attributes:
        tribunal: Sigla, para as mensagens.
        metodo: ``"cjsg"`` ou ``"cjpg"``.
        baixar_janela: O download do endpoint com a entrada já validada e a
            parte da pasta (``_cjsg_baixar``, ``_cjpg_baixar``).
        parse: O ``*_parse`` do endpoint, que lê a pasta.
        dedup_key: A coluna das linhas repetidas entre janelas.
    """

    tribunal: str
    metodo: str
    baixar_janela: Callable[[Any, Retomada], str]
    parse: Callable[[str], pd.DataFrame]
    dedup_key: str

    def baixar(self, inp: BaseModel, janelas: list[tuple[str | None, str | None]]) -> pd.DataFrame:
        """Baixa cada janela que falta na sua parte da pasta de ``inp.retomada`` e lê a pasta."""

        def todas(retomada: Retomada | None) -> str:
            if retomada is None:
                raise TypeError("JanelasNaRetomada: a busca não tem 'retomada'.")
            for inicio, fim in janelas:
                parte = retomada.parte(chave_da_janela(inicio, fim))
                if coleta_completa(parte, None, None, tribunal=self.tribunal):
                    continue
                janela = inp.model_copy(
                    update={"paginas": None, "data_julgamento_inicio": inicio, "data_julgamento_fim": fim}
                )
                self.baixar_janela(janela, parte)
            return str(retomada.pasta)

        def sem_repetidas(tabela: pd.DataFrame) -> pd.DataFrame:
            return sem_repetidos(tabela, self.dedup_key)

        try:
            pasta = baixar_com_retomada(inp, tribunal=self.tribunal, metodo=self.metodo, baixar=todas)
            tabela = self.parse(pasta)
        except ColetaParcialError as erro:
            erro.ajustar_resultado(sem_repetidas)
            raise
        return sem_repetidas(tabela)


__all__ = ["JanelasNaRetomada", "baixar_no_esaj", "ler_pasta_do_esaj"]
