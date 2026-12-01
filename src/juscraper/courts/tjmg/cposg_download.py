"""HTTP-level helpers for the TJMG second-degree case lookup (``cposg``).

A consulta processual de 2a instancia (``www4.tjmg.jus.br/juridico/sf``)
usa duas paginas:

1. ``proc_resultado2.jsp?listaProcessos=<numero>`` — aceita CNJ (20 digitos)
   ou numero TJMG (17 digitos) e lista todos os recursos daquele numero
   (dados resumidos + flag de segredo de justica).
2. ``proc_partes_advogados2.jsp?listaProcessos=<numero TJMG>`` — partes e
   advogados (com OAB) de um recurso. So aceita o numero TJMG; com CNJ o
   backend responde HTTP 500.

Em parte do dia, o portal pede o captcha numerico do TJMG antes da consulta: o
JavaScript pergunta a ``ValidacaoCaptchaAction.exibirCaptcha`` e, sem sessao
validada, as duas paginas respondem HTTP 401 (medido em 01/12/2026: 401 as
10h40, 200 sem captcha as 20h30, horario de Brasilia). O 401 leva a resolver o
captcha na mesma sessao e repetir a pagina (:mod:`.captcha`), como no ``cjsg``.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable

from tqdm.auto import tqdm

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import CaptchaEsgotadoError
from juscraper.core.failures import FALHAS_DE_TRANSPORTE
from juscraper.core.http import RequestFn

from .captcha import PortalCaptcha, exigir_captcha, repetir_revalidando

logger = logging.getLogger("juscraper.tjmg")

BASE = "https://www4.tjmg.jus.br/juridico/sf"
RESULTADO_URL = f"{BASE}/proc_resultado2.jsp"
PARTES_URL = f"{BASE}/proc_partes_advogados2.jsp"

# O backend serve ISO-8859-1 sem declarar charset de forma confiavel.
ENCODING = "iso-8859-1"


PERFIL_CPOSG = "cposg"
"""Perfil HTTP das paginas de resultado e de partes do ``cposg`` e do captcha delas."""


def _corpo_dwr_cposg(code: str, _jsessionid: str) -> str:
    """Corpo DWR 3 da validacao do captcha; o DWR 3 recusa o corpo sem ``instanceId``."""
    return (
        "callCount=1\n"
        "nextReverseAjaxIndex=0\n"
        "c0-scriptName=ValidacaoCaptchaAction\n"
        "c0-methodName=isCaptchaValid\n"
        "c0-id=0\n"
        f"c0-param0=string:{code}\n"
        "batchId=0\n"
        "instanceId=0\n"
        "page=%2Fjuridico%2Fsf%2Fproc_massiva2.jsp\n"
        "scriptSessionId=\n"
        "windowName=\n"
    )


CAPTCHA_CPOSG = PortalCaptcha(BASE, _corpo_dwr_cposg, PERFIL_CPOSG, "cposg")
"""Captcha da consulta de 2a instancia (``www4``), validado por DWR 3."""

FALHAS_DA_CONSULTA: tuple[type[Exception], ...] = (*FALHAS_DE_TRANSPORTE, CaptchaEsgotadoError)
"""Falhas de uma pagina que viram "sem dados" para o numero, sem abortar o lote."""


def _get(request_fn: RequestFn, url: str, numero: str) -> str:
    """GET de uma pagina da consulta, com o retry do perfil e a revalidacao do captcha no 401.

    Raises:
        CaptchaEsgotadoError: O portal recusou o captcha em todas as tentativas.
    """
    resp = repetir_revalidando(
        lambda: request_fn("GET", url, params={"listaProcessos": numero}, perfil=PERFIL_CPOSG),
        lambda: exigir_captcha(request_fn, CAPTCHA_CPOSG),
    )
    return resp.content.decode(ENCODING)


def fetch_resultado(request_fn: RequestFn, numero: str) -> str:
    """Baixa a pagina de resultado (lista de recursos) de um CNJ ou numero TJMG."""
    return _get(request_fn, RESULTADO_URL, numero)


def fetch_partes(request_fn: RequestFn, numero_tjmg: str) -> str | None:
    """Baixa a pagina de partes/advogados de um recurso (numero TJMG, 17 digitos).

    Retorna ``None`` quando a consulta falha apos os retries (status
    retryable esgotado, timeout, erro de conexao ou outro 4xx) ou quando o
    portal recusa o captcha em todas as tentativas.
    """
    try:
        return _get(request_fn, PARTES_URL, numero_tjmg)
    except FALHAS_DA_CONSULTA as exc:
        logger.warning("TJMG cposg: falha ao baixar partes de %s: %s", numero_tjmg, exc)
        return None


def cposg_download(
    numeros: list[str],
    request_fn: RequestFn,
    extract_partes_ids: Callable[[str], list[str]],
    sleep_time: float = 1.0,
) -> list[dict]:
    """Baixa resultado + partes de cada numero.

    ``extract_partes_ids`` recebe o HTML do resultado e devolve os numeros
    TJMG (17 digitos) com link de partes — injetado para manter o parsing
    em ``cposg_parse``.

    Retorna uma lista alinhada com ``numeros``; cada item e
    ``{"id_cnj": numero, "resultado": html | None, "partes": {numero_tjmg: html | None}}``.
    """
    out: list[dict] = []
    falhas: list[str] = []
    for i, numero in enumerate(tqdm(numeros, desc="TJMG cposg")):
        if i and sleep_time:
            time.sleep(sleep_time)
        item: dict = {"id_cnj": numero, "resultado": None, "partes": {}}
        try:
            resultado = fetch_resultado(request_fn, numero)
        # Falha de transporte vira "sem dados" para o numero, sem abortar o
        # lote; inclui 403/429/5xx esgotados e o captcha recusado. Efeito
        # colateral: um bloqueio de IP via 403/429 nao interrompe o lote, que
        # so avisa no fim.
        except FALHAS_DA_CONSULTA as exc:
            logger.warning("TJMG cposg: falha ao consultar %s: %s", numero, exc)
            falhas.append(numero)
            out.append(item)
            continue
        item["resultado"] = resultado
        for numero_tjmg in extract_partes_ids(resultado):
            if sleep_time:
                time.sleep(sleep_time)
            item["partes"][numero_tjmg] = fetch_partes(request_fn, numero_tjmg)
            if item["partes"][numero_tjmg] is None:
                falhas.append(numero_tjmg)
        out.append(item)
    if falhas:
        avisar(
            f"TJMG cposg: {len(falhas)} consulta(s) falharam "
            f"e ficaram sem dados: {falhas}. Rode o cposg de novo para esses numeros.",
            UserWarning,
        )
    return out
