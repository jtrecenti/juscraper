"""Peças baixadas junto com a consulta de um processo (``download_pecas=True``).

Comum ao ``cpopg`` da família ``_trf`` (TRF5, TJPE) e ao ``cpopg`` e ao
``cposg`` da família ``_pje_api`` (TRF1, TRF3): o resultado da consulta de um
CNJ com as peças, o laço que baixa e grava as peças de um processo, o
encerramento delas num bloqueio ou num erro ao gravar, e o aviso das peças que
falharam sozinhas.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Generic, NamedTuple, TypeVar

from .download import gravar_arquivo
from .exceptions import BotChallengeBlockedError, ExtraAusenteError
from .failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ERRO_DE_GRAVACAO,
    avisar_falhas,
    avisar_falhas_de_processos,
    motivo_falha_ou_inesperada,
)

if TYPE_CHECKING:
    import pandas as pd

_Bruto = TypeVar("_Bruto")

#: Pede uma peça: o caminho onde gravá-la e o conteúdo, ou a falha dela
#: (``{"id": ..., "motivo_falha": ...}``) quando a peça é pulada sem erro.
BaixarPeca = Callable[[], "tuple[Path, bytes] | dict[str, Any]"]


class ConsultaComPecas(NamedTuple, Generic[_Bruto]):
    """Resultado da consulta de um CNJ (peças só com ``download_pecas``).

    ``bruto`` é o que o download devolve (o HTML do detalhe no ``_trf``, os
    envelopes JSON no ``_pje_api``), ``None`` no processo ausente ou na
    consulta que falhou. ``encerradas`` conta as peças do fim de
    ``pecas_falhas`` que entraram lá porque o download das peças parou
    (:func:`encerrar_pecas`), com o ``motivo`` do processo.
    """

    bruto: _Bruto | None
    motivo: str | None
    pecas: list[str]
    pecas_falhas: list[dict[str, Any]]
    encerradas: int = 0


def baixar_pecas(
    bruto: _Bruto,
    pecas: Sequence[tuple[object, BaixarPeca]],
    *,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """Baixa e grava as peças de um processo, na ordem; a falha de uma peça não derruba as outras.

    Cada item de ``pecas`` é o id da peça e a função que a pede. O erro ao
    pedir uma peça a põe em ``pecas_falhas`` com o motivo da exceção, e as
    seguintes continuam. O bloqueio anti-bot, ao pedir, e o erro ao gravar
    (:func:`~juscraper.core.download.gravar_arquivo`, que cria a pasta do
    processo) param as peças do processo (:func:`encerrar_pecas`).
    ``ExtraAusenteError`` (extra opcional não instalado) sobe.

    Args:
        bruto: O que o download do processo devolveu, que segue na consulta.
        pecas: Pares ``(id, pedir)``, com ``pedir`` como em :data:`BaixarPeca`.
        rotulo: Tribunal e processo, como ``"TRF5, processo <cnj>"``, para o log.
        logger: Logger do raspador.
    """
    paths: list[str] = []
    falhas: list[dict[str, Any]] = []
    for i, (id_peca, pedir) in enumerate(pecas):
        try:
            resultado = _pedir_peca(id_peca, pedir, rotulo, logger)
            if not isinstance(resultado, dict):
                # ``_pedir_peca`` não deixa subir ``OSError``: o daqui é erro de disco.
                gravar_arquivo(resultado[1], resultado[0])
        except (BotChallengeBlockedError, OSError) as exc:
            return encerrar_pecas(
                ConsultaComPecas(bruto, None, paths, falhas), [p for p, _ in pecas[i:]], exc,
                rotulo=rotulo, logger=logger,
            )
        if isinstance(resultado, dict):
            falhas.append(resultado)
        else:
            paths.append(str(resultado[0]))
    return ConsultaComPecas(bruto, None, paths, falhas)


def _pedir_peca(
    id_peca: object, pedir: BaixarPeca, rotulo: str, logger: logging.Logger
) -> tuple[Path, bytes] | dict[str, Any]:
    """O que ``pedir`` devolve, ou a falha da peça com o motivo do erro; bloqueio e extra ausente sobem."""
    try:
        return pedir()
    except (BotChallengeBlockedError, ExtraAusenteError):
        raise
    except Exception as exc:  # noqa: BLE001 — resiliência por peça: a falha vai para pecas_falhas
        logger.warning("Erro ao baixar peça %s (%s): %s", id_peca, rotulo, exc)
        return {"id": id_peca, COLUNA_MOTIVO_FALHA: motivo_falha_ou_inesperada(exc)}


def encerrar_pecas(
    parcial: ConsultaComPecas[_Bruto],
    restantes: Sequence[object],
    exc: BaseException,
    *,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """A consulta cujas peças pararam em ``exc``, um bloqueio anti-bot ou um erro ao gravar.

    Os dois valem para as peças seguintes: o bloqueio, para a sessão; o erro
    de disco (cheio, sem permissão), tende a se repetir. A peça da vez e as
    seguintes (os ids em ``restantes``), que não serão pedidas, entram em
    ``pecas_falhas`` com o motivo, que vira também o da consulta. O motivo
    sai de :func:`~juscraper.core.failures.motivo_falha_ou_inesperada`:
    ``bloqueio_anti_bot`` e ``erro_de_gravacao`` (o
    :class:`~juscraper.core.download.ErroDeGravacaoError` de
    :func:`~juscraper.core.download.gravar_arquivo`).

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
        f"processo {cnj}, peça {f['id']}: {f[COLUNA_MOTIVO_FALHA]}"
        for cnj, c in zip(cnjs, consultas, strict=True)
        for f in c.pecas_falhas[: len(c.pecas_falhas) - c.encerradas]
    ]
    avisar_falhas(falhas, metodo, "download(s) de peça", "As peças que faltam estão na coluna pecas_falhas.")


def consultas_da_tabela(motivos: Sequence[object], pecas_falhas: Sequence[object]) -> list[ConsultaComPecas[Any]]:
    """As consultas de :func:`avisar_falhas_de_pecas` lidas da tabela do ``cpopg`` (a da pasta de ``retomada``).

    Só as colunas ``motivo_falha`` e ``pecas_falhas`` contam. As encerradas
    são as peças do fim de ``pecas_falhas`` com o motivo do processo, quando
    ele é um dos dois de :func:`encerrar_pecas`: só ela dá à peça
    ``bloqueio_anti_bot`` ou ``erro_de_gravacao``.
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


def avisar_falhas_da_tabela(df: pd.DataFrame, rotulo: str) -> None:
    """Os avisos do lote lidos da tabela do ``cpopg`` (a da pasta de ``retomada``).

    Os processos que falharam e, com a coluna ``pecas_falhas``, as peças
    (:func:`consultas_da_tabela`).
    """
    if df.empty:
        return
    cnjs = df["id_cnj"].tolist()
    motivos = [m if isinstance(m, str) else None for m in df[COLUNA_MOTIVO_FALHA]]
    avisar_falhas_de_processos(cnjs, motivos, rotulo)
    if "pecas_falhas" in df.columns:
        avisar_falhas_de_pecas(cnjs, consultas_da_tabela(motivos, df["pecas_falhas"].tolist()), rotulo)
