"""Peças baixadas junto com a consulta de um processo (``download_pecas=True``).

Comum ao ``cpopg`` da família ``_trf`` (TRF5, TJPE) e à família
``_pje_api`` (``cpopg`` do TRF1, ``cpopg`` e ``cposg`` do TRF3): o resultado da consulta de um
CNJ com as peças, o encerramento das peças de um processo num bloqueio ou num
erro ao gravar, e o aviso das peças que falharam sozinhas.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Generic, NamedTuple, TypeVar

from .failures import COLUNA_MOTIVO_FALHA, avisar_falhas, motivo_falha_ou_inesperada

_Bruto = TypeVar("_Bruto")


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
        restantes: Ids da peça da vez e das seguintes.
        exc: O erro que parou as peças.
        rotulo: Tribunal e processo, como ``"TRF5, processo <cnj>"``, para o log.
        logger: Logger do raspador.
    """
    motivo = motivo_falha_ou_inesperada(exc)
    logger.warning(
        "%s: %s na peça %s; as peças do processo param aqui: %s",
        rotulo, motivo, restantes[0] if restantes else None, exc,
    )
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
