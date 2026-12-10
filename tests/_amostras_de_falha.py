"""Uma amostra de cada classe da matriz de falhas (``CONTRIBUTING.md`` > **Matriz de falhas**).

As chaves de :data:`AMOSTRAS` são os nomes da coluna "Classe" da tabela do
``CONTRIBUTING.md``, conferidos por ``tests/test_matriz_de_falhas.py``. Cada
valor fabrica uma exceção nova, porque os pontos anotam a exceção que
capturam (``add_note``) e a encadeiam.

O esperado de cada ponto sai de :func:`~juscraper.core.failures.destino_da_falha`
e de :func:`~juscraper.core.failures.repetir_resolve` aplicadas à amostra,
nunca escrito à mão: :func:`esperado_no_lote`, :func:`esperado_sem_encerramento`,
:func:`esperado_na_pagina` e :func:`esperado_na_nota`.
"""
from __future__ import annotations

import errno
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import pytest
import requests

from juscraper.aggregators._pdpj_sso.renovacao import SsoPdpjIndisponivelError
from juscraper.core.download import ErroDeGravacaoError
from juscraper.core.exceptions import (
    BotChallengeBlockedError,
    ColetaParcialError,
    ExtraAusenteError,
    FalhaDeAutenticacaoError,
    PaginaInesperadaError,
    PastaRecusadaError,
    RetryExhaustedError,
    SessaoDoPortalRecusadaError,
)
from juscraper.core.failures import (
    MOTIVOS_QUE_ENCERRAM,
    Destino,
    EntradaInvalidaError,
    destino_da_falha,
    motivo_falha_ou_inesperada,
    repetir_resolve,
)
from juscraper.courts._trf.download import SessaoRenovadaExpiradaError


def erro_http(status: int) -> requests.HTTPError:
    """``HTTPError`` com a resposta de status ``status``, como o ``raise_for_status`` a levanta."""
    resposta = requests.Response()
    resposta.status_code = status
    resposta.url = "https://portal.exemplo/consulta"
    return requests.HTTPError(f"{status} Error", response=resposta)


AMOSTRAS: dict[str, Callable[[], BaseException]] = {
    "ImportError": lambda: ImportError("cannot import name 'x' from 'y'"),
    "ExtraAusenteError": lambda: ExtraAusenteError("curl_cffi", "tls", uso="a consulta"),
    "HTTPError 401": lambda: erro_http(401),
    "FalhaDeAutenticacaoError": lambda: FalhaDeAutenticacaoError("o login não vale mais"),
    "ErroSsoPdpj": lambda: SsoPdpjIndisponivelError("o SSO não respondeu"),
    "PastaRecusadaError": lambda: PastaRecusadaError("a pasta é de outra busca"),
    "ColetaParcialError": lambda: ColetaParcialError("parte falhou", resultado=pd.DataFrame(), falhas=[]),
    "KeyboardInterrupt": KeyboardInterrupt,
    "BotChallengeBlockedError": lambda: BotChallengeBlockedError("TRF1", "https://portal.exemplo/consulta"),
    "ErroDeGravacaoError": lambda: ErroDeGravacaoError(errno.ENOSPC, "No space left on device", "/tmp/a.pdf"),
    "PecasEncerradasError": lambda: SessaoRenovadaExpiradaError("a sessão expirou de novo"),
    "HTTPError 500": lambda: erro_http(500),
    "HTTPError 404": lambda: erro_http(404),
    "SessaoDoPortalRecusadaError": lambda: SessaoDoPortalRecusadaError(
        "401 Client Error", response=erro_http(401).response
    ),
    "RetryExhaustedError": lambda: RetryExhaustedError(503, 4),
    "Timeout": lambda: requests.ReadTimeout("sem resposta"),
    "ConnectionError": lambda: requests.ConnectionError("conexão recusada"),
    "PaginaInesperadaError": lambda: PaginaInesperadaError("outra página", tribunal="TJXX", etapa="busca"),
    "EntradaInvalidaError": lambda: EntradaInvalidaError("número fora do formato"),
    "JSONDecodeError": lambda: requests.JSONDecodeError("Expecting value", "<html>", 0),
    "KeyError": lambda: KeyError("campo"),
    "OSError": lambda: OSError(errno.EIO, "falha de leitura"),
    "ValueError": lambda: ValueError("valor fora do formato"),
}


def amostra(nome: str) -> BaseException:
    """Uma exceção nova da classe ``nome`` de :data:`AMOSTRAS`."""
    return AMOSTRAS[nome]()


# O que o teste observa num ponto. "sobe" é a própria amostra subindo (a mesma
# instância); "parcial", um ColetaParcialError com a amostra como causa.
LINHA = "linha"
ENCERRA = "encerra"
SOBE = "sobe"
PARCIAL = "parcial"
NOTA = "nota"
SEM_NOTA = "sem nota"
JUNTA = "junta"
"""O ``ColetaParcialError`` de dentro juntado ao do laço de cima, num ``ColetaParcialError`` novo."""


def esperado_no_lote(exc: BaseException) -> str:
    """O laço de itens: a falha que propaga sobe; a do motivo que encerra encerra o lote; as demais viram linha.

    A :class:`~juscraper.core.pecas.PecasEncerradasError` é de
    ``Destino.ENCERRA``, mas encerra só as peças do processo: o motivo dela não
    está em ``MOTIVOS_QUE_ENCERRAM``, e o lote segue.
    """
    destino = destino_da_falha(exc)
    if destino is Destino.PROPAGA:
        return SOBE
    if destino is Destino.ENCERRA and motivo_falha_ou_inesperada(exc) in MOTIVOS_QUE_ENCERRAM:
        return ENCERRA
    return LINHA


def esperado_sem_encerramento(exc: BaseException) -> str:
    """O ponto que só registra a falha da linha (uma peça, um recurso, um arquivo lido): as outras sobem."""
    return LINHA if destino_da_falha(exc) is Destino.LINHA else SOBE


def esperado_so_propaga(exc: BaseException) -> str:
    """O ponto em que só a falha que propaga sobe, e as demais ficam no registro do item.

    É o parse depois de todos os pedidos (``linhas_de_processos``), em que
    não há lote a encerrar, e o pedido acessório depois do arquivo gravado
    (a checagem de empate do acórdão do eSAJ), que não pode custar o arquivo:
    o bloqueio fica para o item seguinte encontrar. Também a leitura das
    páginas baixadas que falha, que vira nota no erro da página.
    """
    return SOBE if destino_da_falha(exc) is Destino.PROPAGA else LINHA


def esperado_na_pagina(exc: BaseException) -> str:
    """O laço de páginas com algo baixado: a falha que não propaga e que repetir resolve vira coleta parcial.

    A outra sobe como veio, inclusive a interrupção manual, que repetir
    resolve, mas não é falha da coleta.
    """
    return PARCIAL if destino_da_falha(exc) is not Destino.PROPAGA and repetir_resolve(exc) else SOBE


def esperado_na_nota(exc: BaseException) -> str:
    """A nota "repita a chamada" sobre a pasta da retomada: só na falha que repetir resolve."""
    return NOTA if repetir_resolve(exc) else SEM_NOTA


def esperado_na_tentativa_imediata(exc: BaseException) -> frozenset[str]:
    """A nova tentativa imediata (``falha_passageira``, ``falha_de_transporte_passageira``): subconjunto de repetir.

    A falha que repetir não resolve não é tentada de novo; a que resolve pode
    ou não ser, pela regra própria do ponto.
    """
    if repetir_resolve(exc) and destino_da_falha(exc) is not Destino.PROPAGA:
        return frozenset({UMA_TENTATIVA, NOVA_TENTATIVA})
    return frozenset({UMA_TENTATIVA})


UMA_TENTATIVA = "uma tentativa"
NOVA_TENTATIVA = "nova tentativa"


class Ponto(NamedTuple):
    """Um ponto da matriz: o esperado (das funções ``esperado_*``) e o harness que roda o código real.

    ``rodar(exc, tmp_path, monkeypatch)`` injeta ``exc`` onde o ponto a
    captura e devolve a observação (:data:`LINHA`, :data:`ENCERRA`,
    :data:`SOBE`, :data:`PARCIAL`...). O harness não decide o esperado: só
    observa.
    """

    esperado: Callable[[BaseException], str | frozenset[str]]
    rodar: Callable[[BaseException, Path, pytest.MonkeyPatch], str]


def sobe_ou(exc: BaseException, chamar: Callable[[], object]) -> str | None:
    """:data:`SOBE` se ``chamar`` deixa subir a própria ``exc``; :data:`PARCIAL` se sobe um ``ColetaParcialError`` dela.

    ``None`` quando ``chamar`` volta sem erro: o harness observa o resto. Outra
    exceção sobe, e o teste falha com ela.
    """
    try:
        chamar()
    except BaseException as erro:
        if erro is exc:
            return SOBE
        if isinstance(erro, ColetaParcialError) and _na_cadeia(erro, exc):
            return PARCIAL
        raise
    return None


def _na_cadeia(erro: BaseException, exc: BaseException) -> bool:
    atual: BaseException | None = erro
    while atual is not None:
        if atual is exc:
            return True
        atual = atual.__cause__
    return False
