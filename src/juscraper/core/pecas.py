"""Peças baixadas junto com a consulta de um processo (``download_pecas=True``).

Comum ao ``cpopg`` da família ``_trf`` (TRF5, TJPE) e ao ``cpopg`` e ``cposg``
da família ``_pje_api`` (TRF1, TRF3): o laço que baixa e grava as peças, o
encerramento delas (:func:`encerrar_pecas`) e o aviso das que falharam.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Generic, NamedTuple, TypeVar

from ..common.celula import celula_vazia, rotulo_da_celula
from .download import arquivo_ja_baixado, gravar_arquivo
from .failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ERRO_DE_GRAVACAO,
    MOTIVOS_DEFINITIVOS,
    Destino,
    ErroQueEncerra,
    avisar_falhas,
    avisar_falhas_de_processos,
    destino_da_falha,
    falha_vira_linha,
    motivo_falha_ou_inesperada,
)

if TYPE_CHECKING:
    import pandas as pd

_Bruto = TypeVar("_Bruto")


class PecasEncerradasError(ErroQueEncerra):
    """Base do erro de ``Peca.pedir`` que vale também para as peças seguintes do processo (:func:`encerrar_pecas`).

    Encerra só as peças do processo, e não o lote, como a
    :class:`~juscraper.courts._trf.download.SessaoRenovadaExpiradaError`.
    """

    encerra_o_lote = False


class Peca(NamedTuple):
    """Uma peça a baixar (:func:`baixar_pecas`): o id, onde gravá-la e a função que a pede.

    ``pedir`` devolve o conteúdo, ou a falha da peça (``{"id": ..., "motivo_falha": ...}``)
    quando ela é pulada sem erro; só é chamada quando ``destino`` ainda não tem
    a peça (:func:`~juscraper.core.download.arquivo_ja_baixado`).
    """

    id: object
    destino: Path
    pedir: Callable[[], bytes | dict[str, Any]]


class ConsultaComPecas(NamedTuple, Generic[_Bruto]):
    """Resultado da consulta de um CNJ (peças só com ``download_pecas``).

    ``bruto`` é ``None`` no processo ausente ou na consulta que falhou.
    ``encerradas`` conta as peças do fim de ``pecas_falhas`` postas lá por
    :func:`encerrar_pecas`. ``passageira`` é o motivo da primeira peça pedida
    que falhou por motivo passageiro (ver :meth:`motivo_na_pasta`).
    """

    bruto: _Bruto | None
    motivo: str | None
    pecas: list[str]
    pecas_falhas: list[dict[str, Any]]
    encerradas: int = 0
    passageira: str | None = None

    def motivo_na_pasta(self) -> str | None:
        """O motivo que a pasta de ``retomada`` guarda para a consulta: o dela ou o da peça de falha passageira.

        É o ``motivo_na_pasta`` de :class:`~juscraper.utils.consulta_em_lote.LoteDeItens`.
        Com a peça passageira, o processo sai na tabela sem ``motivo_falha``,
        mas a retomada o pede de novo, e :func:`baixar_pecas` pede só as peças
        que faltam. A falha passageira vale também sobre o motivo definitivo
        (o ``nao_encontrado`` de quem só pôde consultar parte das fontes).
        """
        if self.motivo in MOTIVOS_DEFINITIVOS:
            return self.passageira or self.motivo
        return self.motivo or self.passageira


_SEM_DADO = frozenset({"id_cnj", COLUNA_MOTIVO_FALHA})


def sem_o_processo(tabela: pd.DataFrame) -> bool:
    """Se a linha do processo não traz nada além de ``id_cnj`` e ``motivo_falha`` (a lista vazia conta como vazia).

    É o ``sem_dados`` de :class:`~juscraper.utils.consulta_em_lote.LoteDeItens` do ``cpopg`` e do ``cposg``: a
    consulta que não achou o processo, a que falhou e a cujo detalhe o parse recusou.
    """
    return all(
        not valor if isinstance(valor, (list, tuple, dict)) else celula_vazia(valor)
        for coluna in tabela.columns
        if coluna not in _SEM_DADO
        for valor in tabela[coluna]
    )


def baixar_pecas(
    bruto: _Bruto,
    pecas: Sequence[Peca | dict[str, Any]],
    *,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """Baixa e grava as peças de um processo, na ordem; a falha de uma peça não derruba as outras.

    A peça que já está no destino entra em ``pecas`` sem pedido nem pausa. O
    destino de cada falha é o de :func:`~juscraper.core.failures.destino_da_falha`,
    mas a de :data:`~juscraper.core.failures.Destino.ENCERRA` para só as peças
    do processo (:func:`encerrar_pecas`); o lote decide pelo motivo.

    Args:
        bruto: O que o download do processo devolveu, que segue na consulta.
        pecas: As peças do processo, na ordem, como :class:`Peca` ou a falha pronta
            da peça pulada antes de ter onde gravá-la.
        rotulo: Tribunal e processo, como ``"TRF5, processo <cnj>"``, para o log.
        logger: Logger do raspador.
    """
    paths: list[str] = []
    falhas: list[dict[str, Any]] = []
    passageira: str | None = None
    for i, peca in enumerate(pecas):
        if isinstance(peca, dict):
            falhas.append(peca)
            continue
        try:
            feita = _baixar_peca(peca, rotulo, logger)
        except Exception as exc:
            if destino_da_falha(exc) is not Destino.ENCERRA:
                raise
            return _encerrar(ConsultaComPecas(bruto, None, paths, falhas), pecas[i:], exc, rotulo, logger)
        if isinstance(feita, str):
            paths.append(feita)
            continue
        falhas.append(feita)
        if passageira is None and feita[COLUNA_MOTIVO_FALHA] not in MOTIVOS_DEFINITIVOS:
            passageira = feita[COLUNA_MOTIVO_FALHA]
    return ConsultaComPecas(bruto, None, paths, falhas, passageira=passageira)


def _baixar_peca(peca: Peca, rotulo: str, logger: logging.Logger) -> str | dict[str, Any]:
    """O caminho da peça, já no destino ou gravada agora, ou a falha dela; o que encerra ou propaga sobe."""
    if not arquivo_ja_baixado(peca.destino):
        resultado = _pedir_peca(peca, rotulo, logger)
        if isinstance(resultado, dict):
            return resultado
        gravar_arquivo(resultado, peca.destino)
    return str(peca.destino)


def _pedir_peca(peca: Peca, rotulo: str, logger: logging.Logger) -> bytes | dict[str, Any]:
    """O que ``peca.pedir`` devolve, ou a falha da peça (só a de ``Destino.LINHA``; as outras sobem)."""
    try:
        return peca.pedir()
    except Exception as exc:
        if not falha_vira_linha(exc):
            raise
        logger.warning("Erro ao baixar peça %s (%s): %s", peca.id, rotulo, exc)
        return {"id": peca.id, COLUNA_MOTIVO_FALHA: motivo_falha_ou_inesperada(exc)}


def _encerrar(
    parcial: ConsultaComPecas[_Bruto],
    restantes: Sequence[Peca | dict[str, Any]],
    exc: BaseException,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """:func:`encerrar_pecas` com a peça da vez (a 1ª de ``restantes``) e as seguintes, salvo as já no destino.

    As que já estão no destino entram em ``parcial.pecas``, que passa a ser a lista de caminhos da consulta.
    """
    fechadas: list[object] = []
    for i, peca in enumerate(restantes):
        if isinstance(peca, dict):
            fechadas.append(peca["id"])
        elif i and arquivo_ja_baixado(peca.destino):
            parcial.pecas.append(str(peca.destino))
        else:
            fechadas.append(peca.id)
    return encerrar_pecas(parcial, fechadas, exc, rotulo=rotulo, logger=logger)


def encerrar_pecas(
    parcial: ConsultaComPecas[_Bruto],
    restantes: Sequence[object],
    exc: BaseException,
    *,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """A consulta cujas peças pararam em ``exc``: bloqueio anti-bot, erro ao gravar ou :class:`PecasEncerradasError`.

    A peça da vez e as seguintes (``restantes``) entram em ``pecas_falhas`` com
    o motivo de :func:`~juscraper.core.failures.motivo_falha_ou_inesperada`, que
    vira também o da consulta; o do bloqueio e o do erro de disco
    (:data:`~juscraper.core.failures.MOTIVOS_QUE_ENCERRAM`) encerram também o lote.

    Args:
        parcial: O que já foi gravado e as falhas até aqui.
        restantes: Ids da peça da vez e das seguintes (ao menos a da vez).
        exc: O erro que parou as peças.
        rotulo: Tribunal e processo, como ``"TRF5, processo <cnj>"``, para o log.
        logger: Logger do raspador.
    """
    motivo = motivo_falha_ou_inesperada(exc)
    logger.warning("%s: %s na peça %s; as peças do processo param aqui: %s", rotulo, motivo, restantes[0], exc)
    falhas = [*parcial.pecas_falhas, *({"id": i, COLUNA_MOTIVO_FALHA: motivo} for i in restantes)]
    return parcial._replace(motivo=motivo, pecas_falhas=falhas, encerradas=len(restantes))


def avisar_falhas_de_pecas(cnjs: list[str], consultas: Sequence[ConsultaComPecas[Any]], metodo: str) -> None:
    """Um ``UserWarning`` com as peças que falharam sem encerrar as peças do processo.

    As encerradas (:func:`encerrar_pecas`) já estão no aviso dos processos,
    pelo ``motivo_falha`` da linha, e não se repetem aqui.
    """
    falhas = [
        f"processo {rotulo_da_celula(cnj)}, peça {f['id']}: {f[COLUNA_MOTIVO_FALHA]}"
        for cnj, c in zip(cnjs, consultas, strict=True)
        for f in c.pecas_falhas[: len(c.pecas_falhas) - c.encerradas]
    ]
    avisar_falhas(falhas, metodo, "download(s) de peça", "As peças que faltam estão na coluna pecas_falhas.")


def consultas_da_tabela(motivos: Sequence[object], pecas_falhas: Sequence[object]) -> list[ConsultaComPecas[Any]]:
    """As consultas de :func:`avisar_falhas_de_pecas` lidas da tabela do ``cpopg`` (a da pasta de ``retomada``).

    As encerradas são as peças do fim de ``pecas_falhas`` com o motivo do
    processo, quando ele é ``bloqueio_anti_bot`` ou ``erro_de_gravacao``. O
    encerramento por :class:`PecasEncerradasError` não é separado: o motivo
    dele pode ser o de peças que falharam sozinhas.
    """
    consultas: list[ConsultaComPecas[Any]] = []
    for motivo, falhas in zip(motivos, pecas_falhas, strict=True):
        motivo_texto = motivo if isinstance(motivo, str) else None
        lista = list(falhas) if isinstance(falhas, (list, tuple)) else []
        encerradas = 0
        while (
            motivo_texto in (MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_ERRO_DE_GRAVACAO)
            and encerradas < len(lista)
            and lista[-1 - encerradas].get(COLUNA_MOTIVO_FALHA) == motivo_texto
        ):
            encerradas += 1
        consultas.append(ConsultaComPecas(None, motivo_texto, [], lista, encerradas))
    return consultas


def avisar_falhas_da_tabela(df: pd.DataFrame, rotulo: str, *, sinal_nao_encontrado: str | None = None) -> None:
    """Os avisos do lote lidos da tabela do ``cpopg``: os processos e, com ``pecas_falhas``, as peças."""
    if df.empty:
        return
    cnjs = df["id_cnj"].tolist()
    motivos = [m if isinstance(m, str) else None for m in df[COLUNA_MOTIVO_FALHA]]
    avisar_falhas_de_processos(cnjs, motivos, rotulo, sinal_nao_encontrado=sinal_nao_encontrado)
    if "pecas_falhas" in df.columns:
        avisar_falhas_de_pecas(cnjs, consultas_da_tabela(motivos, df["pecas_falhas"].tolist()), rotulo)
