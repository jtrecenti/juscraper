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
from dataclasses import dataclass, field

import requests
from tqdm.auto import tqdm

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import CaptchaEsgotadoError
from juscraper.core.failures import FALHAS_DE_TRANSPORTE
from juscraper.core.http import RequestFn

from .captcha import STATUS_SESSAO_EXPIRADA, PortalCaptcha, exigir_captcha, repetir_revalidando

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


CAPTCHA_CPOSG = PortalCaptcha(BASE, _corpo_dwr_cposg, PERFIL_CPOSG)
"""Captcha da consulta de 2a instancia (``www4``), validado por DWR 3."""

FALHAS_DA_CONSULTA: tuple[type[Exception], ...] = (*FALHAS_DE_TRANSPORTE, CaptchaEsgotadoError)
"""Falhas de uma pagina que viram "sem dados" para o numero, sem abortar o lote."""

MAX_FALHAS_DE_CAPTCHA_SEGUIDAS = 3
"""Paginas seguidas com falha de captcha que param o lote, como o ``max_captcha_esgotado_seguidos`` do TRF6."""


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


def _falha_de_captcha(exc: Exception) -> bool:
    """Se a falha e do captcha: recusado em todas as tentativas, ou HTTP 401 mesmo depois de aceito."""
    if isinstance(exc, CaptchaEsgotadoError):
        return True
    resposta = exc.response if isinstance(exc, requests.HTTPError) else None
    return resposta is not None and resposta.status_code == STATUS_SESSAO_EXPIRADA


@dataclass
class _Lote:
    """Paginas de um lote do ``cposg``, com as falhas e a contagem das falhas de captcha seguidas.

    A validacao do captcha vale para a sessao inteira: falhas seguidas indicam
    pane geral (OCR errando sempre, corpo do DWR mudado, portal que ignora a
    validacao), e cada pagina seguinte pagaria uma rodada completa em vao (ate
    7 requisicoes). Com :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` paginas seguidas
    assim, o lote para: as paginas seguintes saem sem dados e sem requisicao.
    """

    request_fn: RequestFn
    sleep_time: float
    falhas: list[str] = field(default_factory=list)
    sem_consulta: list[str] = field(default_factory=list)
    falhas_de_captcha_seguidas: int = 0

    @property
    def parou(self) -> bool:
        """Se o captcha falhou em :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` paginas seguidas."""
        return self.falhas_de_captcha_seguidas >= MAX_FALHAS_DE_CAPTCHA_SEGUIDAS

    def pagina(self, url: str, numero: str, *, pausar: bool) -> str | None:
        """HTML da pagina, ou ``None`` quando a consulta falha ou o lote ja parou.

        Falha de transporte e captcha recusado (:data:`FALHAS_DA_CONSULTA`)
        viram "sem dados" para o numero, sem abortar o lote. Efeito colateral:
        um bloqueio de IP via 403/429 nao interrompe o lote, que so avisa no
        fim. A falha de captcha soma na contagem; qualquer outro resultado a
        zera. ``pausar`` espera ``sleep_time`` antes da requisicao.
        """
        if self.parou:
            self.sem_consulta.append(numero)
            return None
        if pausar and self.sleep_time:
            time.sleep(self.sleep_time)
        try:
            html = _get(self.request_fn, url, numero)
        except FALHAS_DA_CONSULTA as exc:
            logger.warning("TJMG cposg: falha ao consultar %s: %s", numero, exc)
            self.falhas.append(numero)
            self.falhas_de_captcha_seguidas = self.falhas_de_captcha_seguidas + 1 if _falha_de_captcha(exc) else 0
            return None
        self.falhas_de_captcha_seguidas = 0
        return html

    def avisar(self) -> None:
        """``UserWarning`` com as consultas que falharam e, se o lote parou pelo captcha, as que nao foram feitas."""
        if self.parou:
            avisar(
                f"TJMG cposg: o captcha falhou em {MAX_FALHAS_DE_CAPTCHA_SEGUIDAS} paginas seguidas "
                "(recusado em todas as tentativas, ou HTTP 401 mesmo depois de aceito), e o lote parou. "
                f"{len(self.falhas)} consulta(s) falharam: {self.falhas}; {len(self.sem_consulta)} ficaram "
                f"sem consulta: {self.sem_consulta}. Todas ficaram sem dados; rode o cposg de novo para esses "
                "numeros mais tarde.",
                UserWarning,
            )
        elif self.falhas:
            avisar(
                f"TJMG cposg: {len(self.falhas)} consulta(s) falharam "
                f"e ficaram sem dados: {self.falhas}. Rode o cposg de novo para esses numeros.",
                UserWarning,
            )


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

    A falha de uma pagina (:data:`FALHAS_DA_CONSULTA`) deixa o numero sem
    dados, e o lote segue. Com o captcha falhando em
    :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` paginas seguidas, o lote para: as
    paginas que faltam, do numero corrente e dos seguintes, saem sem dados e
    sem requisicao. Um ``UserWarning`` no fim lista o que ficou sem dados.

    Retorna uma lista alinhada com ``numeros``; cada item e
    ``{"id_cnj": numero, "resultado": html | None, "partes": {numero_tjmg: html | None}}``.
    """
    lote = _Lote(request_fn, sleep_time)
    out: list[dict] = []
    for i, numero in enumerate(tqdm(numeros, desc="TJMG cposg")):
        resultado = lote.pagina(RESULTADO_URL, numero, pausar=i > 0)
        partes = (
            {}
            if resultado is None
            else {n: lote.pagina(PARTES_URL, n, pausar=True) for n in extract_partes_ids(resultado)}
        )
        out.append({"id_cnj": numero, "resultado": resultado, "partes": partes})
    lote.avisar()
    return out
