"""Tentativas e prazo dos pedidos do eSAJ feitos direto na ``requests.Session``.

:data:`TENTATIVAS`, :data:`TIMEOUT` e :func:`falha_de_transporte_passageira`
valem para o cpopg, o cposg e o cjpg (TJSP e TJMS), que
não passam pelo retry de :class:`~juscraper.core.http.HTTPScraper`. O cjsg do
eSAJ usa ``_request_with_retry``, com prazo próprio (ver :mod:`.download`).

O download de um processo (o ``cpopg`` e o ``cposg``) refaz
o processo pelo mesmo laço, :func:`com_novas_tentativas`, e pelo mesmo
critério, :func:`falha_passageira`.

Do portal: o eSAJ usa a mesma marcação (o formulário com ``#mensagemRetorno``) para o erro
passageiro ("Não foi possível executar esta operação") e para o permanente ("O tipo de pesquisa
informado é inválido"), e distinguir pelo texto quebraria na primeira mudança de redação; por
isso os dois repetem até o fim das tentativas, e o raspador não envia o pedido que provoca o
segundo. ``SSLError`` e ``ProxyError`` herdam de ``ConnectionError`` e repetem como ela: o
certificado recusado e o proxy mal configurado não passam, mas a conexão cortada no meio do
handshake costuma passar, e o tipo não separa os casos. Os limites reais de consultas
simultâneas do portal, que o recuo do aviso de consultas simultâneas não acompanha, seguem em
aberto (#687).
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from importlib import import_module
from typing import TypeVar

from juscraper.common.sob_demanda import requests

from ...core.exceptions import PaginaInesperadaError
from ...core.failures import MOTIVO_LIMITE_DE_REQUISICOES, ErroComMotivo, e_status, repetir_resolve
from ...core.http import RETRYABLE_STATUSES
from .processo import MarcacaoInesperadaError

_Resultado = TypeVar("_Resultado")

# Pedidos por processo (cpopg e cposg) ou por página (cjpg) antes de desistir.
TENTATIVAS = 5

# (conexão, leitura), em segundos, de cada pedido. Sem prazo, uma conexão que
# o eSAJ deixa aberta sem responder prende o lote inteiro, e o laço de
# tentativas nunca roda. O prazo estourado vira requests.Timeout, que os laços
# de tentativas tratam (#484). A conexão curta faz o portal fora do ar falhar
# logo, sem 60 s por tentativa.
TIMEOUT = (10, 60)

# Teto, em segundos, da pausa entre dois pedidos do mesmo processo, que dependem da sessão que o abriu e do cursor das
# movimentações: em 29/12/2026, o cursor valia depois de 60 s parado, e mais que isso não foi medido. A pausa entre
# processos não tem teto, porque a busca seguinte reabre a sessão.
PAUSA_NO_PROCESSO = 60.0

# Aviso que o e-SAJ devolve, no lugar do resultado, quando recebe buscas ao
# mesmo tempo na mesma sessão, ou, em alguns tribunais, em sequência rápida
# (ver docs/condutas-dos-sistemas.md). O bloqueio passa em alguns segundos.
_AVISO_CONSULTAS_SIMULTANEAS = "multiplas consultas simult"


class ConsultaBloqueadaError(RuntimeError, ErroComMotivo):
    """A busca voltou com o aviso de consultas simultâneas do e-SAJ; esgotadas as tentativas, vira ``motivo``."""

    motivo = MOTIVO_LIMITE_DE_REQUISICOES


class TentativasEsgotadasError(RuntimeError):
    """O processo falhou em todas as tentativas; o último erro fica em ``__cause__``."""


def verificar_bloqueio(texto: str) -> None:
    """Levanta :class:`ConsultaBloqueadaError` se a busca voltou com o aviso de consultas simultâneas."""
    # Sem esta checagem, a página de aviso (que não tem links) faria o
    # processo parecer inexistente.
    if _AVISO_CONSULTAS_SIMULTANEAS in texto.lower():
        raise ConsultaBloqueadaError("e-SAJ bloqueou a busca por consultas simultâneas; aumente o sleep_time.")


def falha_de_transporte_passageira(erro: BaseException) -> bool:
    """Diz se a falha de ``requests`` pode passar com novo pedido.

    Passam o status de :data:`~juscraper.core.http.RETRYABLE_STATUSES` (o 403
    intermitente do WAF do eSAJ, o 429 e os 5xx), a conexão que não abre ou
    cai no meio do corpo e o prazo estourado. O resto dá o mesmo resultado a
    cada pedido: os demais 4xx, o ``TooManyRedirects``, a URL inválida e o
    corpo que não descomprime.
    """
    erros_de_rede = import_module("juscraper.core.http").ERROS_DE_REDE
    return e_status(erro, *RETRYABLE_STATUSES) or isinstance(erro, erros_de_rede)


def falha_passageira(erro: BaseException) -> bool:
    """Diz se refazer a busca do processo pode dar outro resultado.

    Passam a falha de transporte passageira
    (:func:`falha_de_transporte_passageira`), o
    bloqueio por consultas simultâneas e a página de outro tipo com HTTP 200
    (``PaginaInesperadaError``: a página de erro do eSAJ, a sessão que perdeu
    o processo). A marcação que o código não lê
    (:class:`~juscraper.courts._esaj.processo.MarcacaoInesperadaError`), o
    código impróprio para nome de arquivo e o erro de disco dariam o mesmo
    resultado a cada tentativa.

    É a nova tentativa imediata, mais estreita que a da retomada: só aceita
    o que :func:`~juscraper.core.failures.repetir_resolve` aceita.
    """
    if not repetir_resolve(erro):
        return False
    if isinstance(erro, ConsultaBloqueadaError):
        return True
    if isinstance(erro, requests.RequestException):
        return falha_de_transporte_passageira(erro)
    return isinstance(erro, PaginaInesperadaError) and not isinstance(erro, MarcacaoInesperadaError)


def com_novas_tentativas(
    baixar: Callable[[], _Resultado], id_limpo: str, sleep_time: float, logger: logging.Logger,
) -> _Resultado:
    """Chama ``baixar`` até ele dar certo, em até ``TENTATIVAS`` vezes, enquanto a falha for passageira.

    Cada chamada refaz a busca, que reabre o processo na sessão do eSAJ: sem
    ela, o ``show.do`` e as movimentações voltam com a página de erro. Entre
    uma tentativa e outra, a espera é ``sleep_time``; no bloqueio por
    consultas simultâneas, ela recua exponencialmente, com piso de 1 s.
    Nenhuma espera depois da última tentativa, pois nada viria depois dela.
    O aviso de cada nova tentativa sai em ``logger``, o do módulo do grau.

    Raises:
        TentativasEsgotadasError: Todas as tentativas falharam; o último erro
            fica em ``__cause__``.
        Exception: A primeira falha que não é passageira, como veio.
    """
    ultimo_erro: Exception | None = None
    for tentativa in range(TENTATIVAS):
        try:
            return baixar()
        except Exception as erro:
            # O que não é passageiro sobe como veio, na primeira tentativa.
            if not falha_passageira(erro):
                raise
            ultimo_erro = erro
        if tentativa < TENTATIVAS - 1:
            espera = _espera(ultimo_erro, tentativa, sleep_time)
            logger.warning("Processo %s: %s Tentando novamente em %.1f segundos.", id_limpo, ultimo_erro, espera)
            time.sleep(espera)
    raise TentativasEsgotadasError(
        f"Processo {id_limpo}: {TENTATIVAS} tentativas sem sucesso; último erro: {ultimo_erro}"
    ) from ultimo_erro


def _espera(erro: Exception, tentativa: int, sleep_time: float) -> float:
    if isinstance(erro, ConsultaBloqueadaError):
        return float(max(sleep_time, 1) * 2**tentativa)
    return sleep_time
