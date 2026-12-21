"""O que os lotes por item do STM dividem: movimentações, pautas e modais.

Cada lote recebe um id ou uma coleção deles, pede um item por vez pelo laço
comum (``consultar_em_lote``), em duas rodadas
(:func:`consultar_em_duas_rodadas`), e devolve uma consulta por item, com a
falha no motivo. O id fora da forma esperada sai ``entrada_invalida`` no laço
comum (``valido=``), sem pedido nem a espera de ``sleep_time``.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from typing import TypeGuard

import pandas as pd
from tqdm.auto import tqdm

from ...core.celula import rotulo_da_celula
from ...core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVOS_DEFINITIVOS,
    _ComMotivo,
    _Consulta,
    _Item,
    consultar_em_lote,
)
from ...utils.pagination import Retomada

MOTIVO_RESPOSTA_VAZIA = "resposta_vazia"
"""Motivo interno da resposta vazia, que só vai para o índice da pasta de ``retomada``.

O portal responde vazio (HTTP 200 sem conteúdo) tanto ao item que não tem o
que trazer (o processo sem movimentação, a sessão sem pauta) quanto a uma falha
passageira. Na tabela, o item sai sem motivo; no índice, o motivo faz a
retomada pedi-lo de novo, porque não é definitivo.
"""

#: Pausa, em segundos, antes da segunda rodada, a dos itens que vieram vazios ou falharam. Fica longe dos
#: ~5 s em que a Consulta Judicial Unificada fecha a conexão ociosa: com 10 s, a conexão já fechada é trocada
#: antes do pedido, em vez de cair no meio dele (medido em 07/12/2026).
PAUSA_ANTES_DA_SEGUNDA_RODADA = 10.0

#: O trecho dos avisos de vazios que diz o que a segunda rodada já fez.
SEGUNDA_RODADA_JA_PEDIU = "a segunda rodada já os pediu de novo, salvo se um bloqueio encerrou o lote"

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


def _repetir(consulta: _ComMotivo) -> bool:
    """Se a segunda rodada pede o item de novo: veio vazio ou falhou por motivo passageiro."""
    return consulta.motivo is not None and consulta.motivo not in MOTIVOS_DEFINITIVOS


def consultar_em_duas_rodadas(  # noqa: PLR0913 - o lote, os três ganchos, a pausa, a pasta e o rótulo
    itens: Sequence[_Item],
    consultar: Callable[[_Item, _Consulta | None], _Consulta],
    falha: Callable[[_Item, str | None], _Consulta],
    *,
    sleep_time: float,
    retomada: Retomada | None,
    tabela_do_item: Callable[[_Item, _Consulta], pd.DataFrame],
    descricao: str,
    valido: Callable[[_Item], bool],
) -> tuple[list[_Consulta], list[str | None]]:
    """A consulta de cada item, em duas rodadas, e o motivo final de cada um, na ordem de ``itens``.

    A primeira rodada pede cada item. A segunda, depois de
    :data:`PAUSA_ANTES_DA_SEGUNDA_RODADA` segundos, pede de novo os que vieram
    vazios (:data:`MOTIVO_RESPOSTA_VAZIA`)
    ou falharam por motivo passageiro, e a consulta nova substitui a da
    primeira. ``consultar(item, anterior)`` recebe ``None`` na primeira
    rodada e, na segunda, a consulta da primeira, para decidir com as duas
    respostas (o modal sem corpo nas duas sai ``nao_encontrado``; o que veio
    com corpo numa delas existe). O bloqueio do WAF
    encerra o lote (os itens seguintes saem com ``falha(item, motivo)``, sem
    pedido) e dispensa a segunda rodada. O item que ``valido`` recusa sai
    ``falha(item, "entrada_invalida")``, sem pedido nem espera, e não volta na
    segunda rodada (o motivo é definitivo).

    Com ``retomada`` (unidade ``item``), cada item vai para a pasta como
    ``tabela_do_item``; a segunda rodada pede de novo o que não está
    concluído na pasta, e o motivo final sai do índice dela. O bloqueio, em
    qualquer rodada, levanta ``ColetaParcialError`` dentro do laço comum.

    Returns:
        As consultas (sem ``retomada``, uma por item, com a da segunda rodada
            no lugar; com ``retomada``, as da primeira) e o motivo final de
            cada item, ``None`` no sucesso.
    """
    # A consulta da primeira rodada, só a dos itens que a segunda pede de novo (no lote grande, uma fração).
    primeira: dict[int, _Consulta] = {}

    def lote(posicoes: Sequence[int], rodada: int) -> list[_Consulta]:
        def consultar_um(i: int) -> _Consulta:
            consulta = consultar(itens[i], primeira.get(i))
            if rodada == 1 and _repetir(consulta):
                primeira[i] = consulta
            return consulta

        return consultar_em_lote(
            tqdm(posicoes, desc=f"{descricao} ({rodada}ª rodada)" if rodada > 1 else descricao),
            consultar_um,
            lambda i, motivo: falha(itens[i], motivo),
            sleep_time=sleep_time,
            retomada=retomada,
            tabela_do_item=lambda i, consulta: tabela_do_item(itens[i], consulta),
            valido=lambda i: valido(itens[i]),
        )

    todas = range(len(itens))
    consultas = lote(todas, 1)
    if retomada is not None:
        # A pasta conta a posição na sequência pedida: a segunda rodada passa todas, e as concluídas ficam de fora.
        return consultas, _segunda_rodada_na_pasta(consultas, len(itens), retomada, lambda: lote(todas, 2))
    bloqueado = any(c.motivo == MOTIVO_BLOQUEIO_ANTI_BOT for c in consultas)
    repetir = [] if bloqueado else [i for i, consulta in enumerate(consultas) if _repetir(consulta)]
    if repetir:
        time.sleep(PAUSA_ANTES_DA_SEGUNDA_RODADA)
        for i, consulta in zip(repetir, lote(repetir, 2), strict=True):
            consultas[i] = consulta
    return consultas, [c.motivo for c in consultas]


def _segunda_rodada_na_pasta(
    consultas: Sequence[_ComMotivo], n_itens: int, retomada: Retomada, rodar: Callable[[], object]
) -> list[str | None]:
    """A segunda rodada com a pasta, que pede de novo o que não está concluído; o motivo final de cada item.

    O bloqueio, em qualquer rodada, levanta ``ColetaParcialError`` dentro do
    laço comum: chegando aqui, todo item está na pasta.
    """
    if any(map(_repetir, consultas)):
        time.sleep(PAUSA_ANTES_DA_SEGUNDA_RODADA)
        rodar()
    gravadas = retomada.gravadas()
    return [gravadas[posicao].motivo for posicao in range(1, n_itens + 1)]


def separar_falhas_e_vazios(
    ids: Sequence[object], motivos: Sequence[str | None], rotulo: str
) -> tuple[list[str], list[str]]:
    """As falhas (``"<rotulo> <id>: <motivo>"``) e os ids que continuaram vazios, para os dois avisos do lote."""
    falhas = [
        f"{rotulo} {rotulo_da_celula(i)}: {m}"
        for i, m in zip(ids, motivos, strict=True)
        if m and m != MOTIVO_RESPOSTA_VAZIA
    ]
    vazios = [str(i) for i, m in zip(ids, motivos, strict=True) if m == MOTIVO_RESPOSTA_VAZIA]
    return falhas, vazios
