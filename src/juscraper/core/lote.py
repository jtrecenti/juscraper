"""Laço comum dos downloads em lote.

Usado por ``baixar_acordaos``, ``baixar_acordaos_por_processo`` e ``baixar_sentencas`` do eSAJ e por
``baixar_inteiros_teores`` do TSE.

Uma linha de entrada vira uma linha de saída, com o caminho do arquivo ou o
motivo da falha. O bloqueio anti-bot vale para a sessão inteira: a primeira
linha que sai :data:`~juscraper.core.failures.MOTIVO_BLOQUEIO_ANTI_BOT`
encerra o lote, e as seguintes saem com o mesmo motivo, sem pedido, por
:func:`~juscraper.core.failures.consultar_em_lote`. Só o raspador que detecta
o bloqueio chega a esse motivo. ``DownloadEmLote.encerrar`` acrescenta outra
condição de parada.

O erro ao gravar o arquivo (:class:`~juscraper.core.download.ErroDeGravacaoError`:
disco cheio, pasta sem permissão) tende a se repetir no arquivo seguinte, que
seria baixado à toa: a linha sai
:data:`~juscraper.core.failures.MOTIVO_ERRO_DE_GRAVACAO` e encerra o lote do
mesmo jeito, com as linhas já baixadas no retorno.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NamedTuple

import pandas as pd

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    EXCECOES_DE_FALHA_POR_LINHA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ERRO_DE_GRAVACAO,
    ErroComMotivo,
    avisar_falhas,
    consultar_em_lote,
    motivo_falha_ou_inesperada,
)

if TYPE_CHECKING:
    from juscraper.utils.pagination.retomada import Retomada

_FALHAS_DA_LINHA: tuple[type[BaseException], ...] = (
    *EXCECOES_DE_FALHA_POR_LINHA, PaginaInesperadaError, ErroComMotivo,
)
"""Exceções de ``baixar`` que viram linha de falha em todo lote, sem lista por lote.

O motivo de cada uma sai de :func:`~juscraper.core.failures.motivo_falha_ou_inesperada`.
"""


@dataclass(frozen=True)
class DownloadEmLote:
    """O que muda entre os downloads em lote.

    Attributes:
        origem: De onde vem a tabela (``"cjsg"``, ``"cjpg"``), para a
            mensagem da coluna que falta.
        colunas: Colunas que o download de uma linha lê.
        coluna_caminho: Coluna com o caminho do arquivo (``None`` na falha).
        descricao: O que falhou, no plural, para o aviso agregado.
        logger: Logger do módulo do download, que registra a falha de cada linha.
        rotulo: Identifica a linha (de ``itertuples``) no log e no aviso agregado.
        encerrar: Recebe os motivos das linhas já processadas (``None`` no
            sucesso) e diz se o lote acaba; as linhas seguintes saem com o
            motivo da última, sem pedido.
    """

    origem: str
    colunas: tuple[str, ...]
    coluna_caminho: str
    descricao: str
    logger: logging.Logger
    rotulo: Callable[[Any], str]
    encerrar: Callable[[list[str | None]], bool] | None = None


class _Download(NamedTuple):
    caminho: str | None
    motivo: str | None


def _pelos_motivos(
    regra: Callable[[list[str | None]], bool] | None,
) -> Callable[[list[_Download]], bool]:
    """O erro de gravação ou ``regra``, que lê motivos, na forma que :func:`consultar_em_lote` chama."""

    def encerrar(feitos: list[_Download]) -> bool:
        if feitos[-1].motivo == MOTIVO_ERRO_DE_GRAVACAO:
            return True
        return regra is not None and regra([d.motivo for d in feitos])

    return encerrar


def baixar_em_lote(  # noqa: PLR0913 - a tabela, o download, a política do lote e a pasta da retomada
    tabela: pd.DataFrame,
    baixar: Callable[[Any], str],
    lote: DownloadEmLote,
    metodo: str,
    *,
    retomada: Retomada | None = None,
    tabela_do_item: Callable[[Any, _Download], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """``tabela`` com ``lote.coluna_caminho`` e :data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`.

    Viram linha de falha as
    :data:`~juscraper.core.failures.EXCECOES_DE_FALHA_POR_LINHA`, a
    :class:`~juscraper.core.exceptions.PaginaInesperadaError` e a
    :class:`~juscraper.core.failures.ErroComMotivo`; qualquer outra
    exceção de ``baixar`` propaga e encerra o lote. A página inesperada sai
    :data:`~juscraper.core.failures.MOTIVO_RESPOSTA_INESPERADA`, e o lote segue.

    Args:
        tabela: Linhas de entrada.
        baixar: Baixa o arquivo de uma linha de ``itertuples`` e devolve o caminho.
        lote: Ver :class:`DownloadEmLote`.
        metodo: Nome qualificado do método público, para o aviso.
        retomada: A pasta da coleta retomável, repassada ao laço de itens
            (:func:`~juscraper.core.failures.consultar_em_lote`).
        tabela_do_item: A tabela que vai para a pasta, de uma linha e do
            download dela; obrigatória com ``retomada``.

    Raises:
        ValueError: ``tabela`` com colunas, mas sem alguma das ``lote.colunas``.

    Returns:
        As linhas de ``tabela`` com as duas colunas; as falhas saem também num único ``UserWarning`` ao fim.
            A tabela de forma ``(0, 0)``, como a do cjsg/cjpg sem resultado, sai só com as duas colunas,
            sem pedido nem aviso.
    """
    faltando = set(lote.colunas) - set(tabela.columns)
    if faltando and tabela.shape != (0, 0):
        raise ValueError(f"{lote.origem} sem as colunas {sorted(faltando)}.")

    def baixar_linha(linha: object) -> _Download:
        try:
            return _Download(baixar(linha), None)
        except _FALHAS_DA_LINHA as erro:
            motivo, mensagem = motivo_falha_ou_inesperada(erro), str(erro)
        if motivo in (MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_ERRO_DE_GRAVACAO):
            lote.logger.warning("%s: %s em %s; o lote para aqui: %s", metodo, motivo, lote.rotulo(linha), mensagem)
        else:
            lote.logger.info("%s: %s", lote.rotulo(linha), mensagem)
        return _Download(None, motivo)

    linhas = list(tabela.itertuples(index=False))
    encerrar = _pelos_motivos(lote.encerrar)
    downloads = consultar_em_lote(
        linhas, baixar_linha, lambda motivo: _Download(None, motivo), sleep_time=0, encerrar=encerrar,
        retomada=retomada, tabela_do_item=tabela_do_item,
    )
    falhas = [f"{lote.rotulo(linha)}: {d.motivo}" for linha, d in zip(linhas, downloads, strict=True) if d.motivo]
    avisar_falhas(falhas, metodo, lote.descricao)
    colunas = {lote.coluna_caminho: [d.caminho for d in downloads], COLUNA_MOTIVO_FALHA: [d.motivo for d in downloads]}
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return tabela.assign(**colunas)  # type: ignore[arg-type]
