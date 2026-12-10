"""Peças baixadas junto com a consulta de um processo (``download_pecas=True``).

Comum ao ``cpopg`` da família ``_trf`` (TRF5, TJPE) e ao ``cpopg`` e ao
``cposg`` da família ``_pje_api`` (TRF1, TRF3): o resultado da consulta de um
CNJ com as peças, o laço que baixa e grava as peças de um processo (sem pedir
a que já está no destino), o encerramento delas num bloqueio, num erro ao
gravar ou num erro que a família diz valer para as peças seguintes
(:class:`PecasEncerradasError`), o motivo que faz a ``retomada`` pedir de novo o processo com peça que
falhou por motivo passageiro, e o aviso das peças que falharam sozinhas.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Generic, NamedTuple, TypeVar

from .download import arquivo_ja_baixado, gravar_arquivo
from .exceptions import BotChallengeBlockedError, ExtraAusenteError
from .failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ERRO_DE_GRAVACAO,
    MOTIVOS_DEFINITIVOS,
    avisar_falhas,
    avisar_falhas_de_processos,
    motivo_falha_ou_inesperada,
)

if TYPE_CHECKING:
    import pandas as pd

_Bruto = TypeVar("_Bruto")


class PecasEncerradasError(Exception):
    """Base do erro de ``Peca.pedir`` que vale também para as peças seguintes do processo.

    :func:`baixar_pecas` não pede as seguintes: a peça da vez e elas vão
    para ``pecas_falhas`` por :func:`encerrar_pecas`, com o motivo da
    exceção (:func:`~juscraper.core.failures.motivo_falha_ou_inesperada`).
    A família herda esta base junto com o erro que já levanta, como a
    sessão do PJe renovada nas peças que expira de novo
    (:class:`~juscraper.courts._trf.download.SessaoRenovadaExpiradaError`).
    """


class Peca(NamedTuple):
    """Uma peça a baixar (:func:`baixar_pecas`): o id, onde gravá-la e a função que a pede.

    ``pedir`` faz o pedido (com a pausa de ``sleep_time``) e confere a
    resposta: devolve o conteúdo, ou a falha da peça
    (``{"id": ..., "motivo_falha": ...}``) quando ela é pulada sem erro. Só é
    chamada quando ``destino`` ainda não tem a peça
    (:func:`~juscraper.core.download.arquivo_ja_baixado`): o sufixo ``.pdf``
    faz conferir o cabeçalho do PDF; outro, que o arquivo não esteja vazio.
    """

    id: object
    destino: Path
    pedir: Callable[[], bytes | dict[str, Any]]


class ConsultaComPecas(NamedTuple, Generic[_Bruto]):
    """Resultado da consulta de um CNJ (peças só com ``download_pecas``).

    ``bruto`` é o que o download devolve (o HTML do detalhe no ``_trf``, os
    envelopes JSON no ``_pje_api``), ``None`` no processo ausente ou na
    consulta que falhou. ``encerradas`` conta as peças do fim de
    ``pecas_falhas`` que entraram lá porque o download das peças parou
    (:func:`encerrar_pecas`), com o ``motivo`` do processo. ``passageira`` é
    o motivo da primeira peça pedida que falhou por motivo passageiro (fora
    de :data:`~juscraper.core.failures.MOTIVOS_DEFINITIVOS`), o que faz a
    retomada pedir o processo de novo (:meth:`motivo_na_pasta`); a falha
    pronta, sem pedido (o id que não serve para nome de arquivo), não conta,
    porque pedir de novo daria o mesmo id.
    """

    bruto: _Bruto | None
    motivo: str | None
    pecas: list[str]
    pecas_falhas: list[dict[str, Any]]
    encerradas: int = 0
    passageira: str | None = None

    def motivo_na_pasta(self) -> str | None:
        """O motivo que a pasta de ``retomada`` guarda para a consulta: o dela ou o da peça de falha passageira.

        É o ``motivo_na_pasta`` de
        :func:`~juscraper.core.failures.consultar_em_lote`. O processo baixado
        cuja peça falhou por motivo passageiro (:attr:`passageira`: rede,
        ``http_5xx``, ``nao_pdf``) sai na tabela sem ``motivo_falha``, mas vai
        para o índice da pasta com o motivo da peça, e a retomada o pede de
        novo, com as requisições do processo; :func:`baixar_pecas` pula as
        peças já gravadas e pede só as que faltam. A peça de falha definitiva,
        ou pulada sem pedido, não faz pedir de novo.
        """
        return self.motivo or self.passageira


def baixar_pecas(
    bruto: _Bruto,
    pecas: Sequence[Peca | dict[str, Any]],
    *,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """Baixa e grava as peças de um processo, na ordem; a falha de uma peça não derruba as outras.

    Cada item de ``pecas`` é uma :class:`Peca` ou a falha pronta da peça que
    o raspador pulou antes de ter onde gravá-la (o id que não serve para
    nome de arquivo). A peça que já está no destino
    (:func:`~juscraper.core.download.arquivo_ja_baixado`) entra em
    ``pecas`` sem pedido nem pausa, com ou sem ``retomada``: repetir a
    chamada, ou a retomada pedir de novo o processo
    (:meth:`ConsultaComPecas.motivo_na_pasta`), baixa só as peças que faltam. O erro ao pedir
    uma peça a põe em ``pecas_falhas`` com o motivo da exceção, e as
    seguintes continuam. O bloqueio anti-bot, ao pedir, e o erro ao gravar
    (:func:`~juscraper.core.download.gravar_arquivo`, que cria a pasta do
    processo) param as peças do processo (:func:`encerrar_pecas`), como o
    :class:`PecasEncerradasError` que ``pedir`` levanta.
    ``ExtraAusenteError`` (extra opcional não instalado) sobe.

    Args:
        bruto: O que o download do processo devolveu, que segue na consulta.
        pecas: As peças do processo, na ordem, como :class:`Peca` ou falha pronta.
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
        except (BotChallengeBlockedError, OSError, PecasEncerradasError) as exc:
            return _encerrar(bruto, paths, falhas, pecas[i:], exc, rotulo, logger)
        if isinstance(feita, str):
            paths.append(feita)
            continue
        falhas.append(feita)
        if passageira is None and feita[COLUNA_MOTIVO_FALHA] not in MOTIVOS_DEFINITIVOS:
            passageira = feita[COLUNA_MOTIVO_FALHA]
    return ConsultaComPecas(bruto, None, paths, falhas, passageira=passageira)


def _baixar_peca(peca: Peca, rotulo: str, logger: logging.Logger) -> str | dict[str, Any]:
    """O caminho da peça, já no destino ou gravada agora, ou a falha dela; bloqueio e erro de disco sobem."""
    if not arquivo_ja_baixado(peca.destino):
        resultado = _pedir_peca(peca, rotulo, logger)
        if isinstance(resultado, dict):
            return resultado
        # ``_pedir_peca`` não deixa subir ``OSError``: o daqui é erro de disco.
        gravar_arquivo(resultado, peca.destino)
    return str(peca.destino)


def _pedir_peca(peca: Peca, rotulo: str, logger: logging.Logger) -> bytes | dict[str, Any]:
    """O que ``peca.pedir`` devolve, ou a falha da peça com o motivo do erro; bloqueio, encerramento e extra ausente sobem."""
    try:
        return peca.pedir()
    except (BotChallengeBlockedError, PecasEncerradasError, ExtraAusenteError):
        raise
    except Exception as exc:  # noqa: BLE001 — resiliência por peça: a falha vai para pecas_falhas
        logger.warning("Erro ao baixar peça %s (%s): %s", peca.id, rotulo, exc)
        return {"id": peca.id, COLUNA_MOTIVO_FALHA: motivo_falha_ou_inesperada(exc)}


def _encerrar(  # noqa: PLR0913 - a consulta parcial, as peças restantes e o log
    bruto: _Bruto,
    paths: list[str],
    falhas: list[dict[str, Any]],
    restantes: Sequence[Peca | dict[str, Any]],
    exc: BaseException,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """:func:`encerrar_pecas` com a peça da vez (a 1ª de ``restantes``) e as seguintes, salvo as já no destino."""
    fechadas: list[object] = []
    for i, peca in enumerate(restantes):
        if isinstance(peca, dict):
            fechadas.append(peca["id"])
        elif i and arquivo_ja_baixado(peca.destino):
            paths.append(str(peca.destino))
        else:
            fechadas.append(peca.id)
    return encerrar_pecas(ConsultaComPecas(bruto, None, paths, falhas), fechadas, exc, rotulo=rotulo, logger=logger)


def encerrar_pecas(
    parcial: ConsultaComPecas[_Bruto],
    restantes: Sequence[object],
    exc: BaseException,
    *,
    rotulo: str,
    logger: logging.Logger,
) -> ConsultaComPecas[_Bruto]:
    """A consulta cujas peças pararam em ``exc``: bloqueio anti-bot, erro ao gravar ou :class:`PecasEncerradasError`.

    Os três valem para as peças seguintes: o bloqueio, para a sessão; o erro
    de disco (cheio, sem permissão), tende a se repetir; o
    :class:`PecasEncerradasError` é a família que diz. A peça da vez e as
    seguintes (os ids em ``restantes``), que não serão pedidas, entram em
    ``pecas_falhas`` com o motivo, que vira também o da consulta. O motivo
    sai de :func:`~juscraper.core.failures.motivo_falha_ou_inesperada`:
    ``bloqueio_anti_bot``, ``erro_de_gravacao`` (o
    :class:`~juscraper.core.download.ErroDeGravacaoError` de
    :func:`~juscraper.core.download.gravar_arquivo`) e, no
    :class:`PecasEncerradasError` do ``_trf``, ``resposta_inesperada``. Os
    três são passageiros: com ``retomada``, o processo é pedido de novo
    (:meth:`ConsultaComPecas.motivo_na_pasta`).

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
    ele é ``bloqueio_anti_bot`` ou ``erro_de_gravacao``: só
    :func:`encerrar_pecas` dá esses motivos à peça. O encerramento com
    ``resposta_inesperada`` (a sessão renovada do ``_trf`` que expira de
    novo, :class:`PecasEncerradasError`) não é separado: o processo pode
    sair ``resposta_inesperada`` pelo parser com peças que falharam
    sozinhas pelo mesmo motivo (``_pje_api``), e contá-las como encerradas
    as tiraria do aviso. Essas peças encerradas aparecem também no aviso
    das peças, além do processo no aviso dos processos.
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
