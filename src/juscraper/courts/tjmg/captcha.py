"""Captcha numérico dos portais do TJMG e a revalidação da sessão no HTTP 401.

Dois portais do TJMG pedem o mesmo captcha: a jurisprudência
(``www5.tjmg.jus.br/jurisprudencia``, o ``cjsg``) e a consulta processual de
2a instância (``www4.tjmg.jus.br/juridico/sf``, o ``cposg``). Nos dois, a
imagem sai de ``captcha.svl`` (5 dígitos) e a resposta é validada pela ação DWR
``ValidacaoCaptchaAction.isCaptchaValid``, que marca a sessão do servidor como
validada. Muda a versão do DWR, e com ela o corpo do POST (:class:`PortalCaptcha`).

A validação expira, e o portal passa a responder HTTP 401 ao pedido que exige
sessão validada: na jurisprudência, no 16º pedido depois da validação;
no ``cposg``, a partir do momento em que o portal começa a pedir o captcha, o
que ele faz só em parte do dia (o JavaScript da consulta pergunta antes a
``ValidacaoCaptchaAction.exibirCaptcha``). Quem baixa repete o pedido depois de
revalidar, por :func:`repetir_revalidando`.

A sessão não depende do formulário de busca, que na de acórdãos tem 828 KB: a
imagem do captcha abre a sessão quando ela não existe, e a resposta 401 a uma
sessão que o servidor perdeu já traz o cookie da nova. Nos dois casos, a imagem
e a validação bastam (medido em 25/12/2026, na jurisprudência).
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import requests

from juscraper.core.captcha import decifrar_captcha, exigir_txtcaptcha
from juscraper.core.exceptions import CaptchaEsgotadoError
from juscraper.core.failures import e_status
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import PaginaEsperada, exigir_pagina

logger = logging.getLogger("juscraper.tjmg")

T = TypeVar("T")

STATUS_SESSAO_EXPIRADA = 401
"""Status com que os portais do TJMG recusam o pedido de uma sessão sem captcha validado."""

# Resposta do DWR à validação aceita, nas duas versões: ``('0','0',true)`` no
# DWR 2 (``www5``) e ``("0","0",true)`` no DWR 3 (``www4``).
_VALIDO_RE = re.compile(r"""\(\s*["']0["']\s*,\s*["']0["']\s*,\s*true\s*\)""")

_IMAGEM = PaginaEsperada(
    "TJMG",
    "captcha",
    lambda conteudo: not conteudo.lstrip().startswith(b"<"),
    "a imagem do captcha",
    "o portal respondeu com uma página no lugar dela",
)


@dataclass(frozen=True)
class PortalCaptcha:
    """Endereço e corpo DWR da validação do captcha num portal do TJMG.

    Attributes:
        base: Raiz da aplicação, onde ficam ``captcha.svl`` e ``dwr/``.
        corpo_dwr: Monta o corpo ``text/plain`` do POST DWR a partir do código
            lido na imagem e do ``JSESSIONID`` da sessão.
        perfil: Perfil HTTP das requisições da imagem e da validação; nomeia
            o portal nos avisos (``"cjsg"``, ``"cposg"``).
    """

    base: str
    corpo_dwr: Callable[[str, str], str]
    perfil: str

    @property
    def imagem_url(self) -> str:
        """URL da imagem do captcha (o servlet sorteia uma nova a cada pedido)."""
        return f"{self.base}/captcha.svl"

    @property
    def validar_url(self) -> str:
        """URL da chamada DWR que valida o código na sessão."""
        return f"{self.base}/dwr/call/plaincall/ValidacaoCaptchaAction.isCaptchaValid.dwr"


def _imagem(request_fn: RequestFn, portal: PortalCaptcha) -> bytes:
    """Os bytes de uma imagem nova, conferidos por :data:`_IMAGEM`."""
    resposta = request_fn("GET", f"{portal.imagem_url}?{time.time()}", perfil=portal.perfil)
    return exigir_pagina(resposta.content, _IMAGEM, url=portal.imagem_url)


def resolver_captcha(
    request_fn: RequestFn,
    portal: PortalCaptcha,
    *,
    jsessionid: Callable[[], str] = str,
    max_attempts: int = 3,
) -> bool:
    """Lê a imagem do captcha com o ``txtcaptcha`` e valida o código pelo DWR.

    Devolve ``True`` quando o portal aceita um código. A validação fica na
    sessão do servidor, e os pedidos seguintes da mesma sessão passam. As até
    ``max_attempts`` voltas são de leitura errada do OCR, cada uma com imagem
    nova, e não substituem o retry de transporte do perfil HTTP. ``jsessionid``
    é lido depois da imagem, que pode ser quem abre a sessão.

    Raises:
        PaginaInesperadaError: Uma página HTML veio no lugar da imagem.
        TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha`` não está
            instalado.
    """
    exigir_txtcaptcha("TJMG")  # antes da rede: sem o pacote, nenhum código seria lido

    for attempt in range(1, max_attempts + 1):
        code = decifrar_captcha(_imagem(request_fn, portal), tribunal="TJMG", mask="[0-9]", length=5)
        resp = request_fn(
            "POST",
            portal.validar_url,
            data=portal.corpo_dwr(code, jsessionid()),
            headers={"Content-Type": "text/plain"},
            perfil=portal.perfil,
        )
        if _VALIDO_RE.search(resp.text):
            return True
        logger.warning("TJMG %s: captcha attempt %s failed (code=%s)", portal.perfil, attempt, code)
    return False


def exigir_captcha(
    request_fn: RequestFn,
    portal: PortalCaptcha,
    *,
    jsessionid: Callable[[], str] = str,
    max_attempts: int = 3,
) -> None:
    """:func:`resolver_captcha`, levantando quando o portal recusa todos os códigos.

    Raises:
        CaptchaEsgotadoError: O portal recusou o captcha nas ``max_attempts``
            tentativas (motivo ``captcha_esgotado``).
    """
    if not resolver_captcha(request_fn, portal, jsessionid=jsessionid, max_attempts=max_attempts):
        raise CaptchaEsgotadoError(f"TJMG captcha validation failed after {max_attempts} attempts.")


def repetir_revalidando(
    baixar: Callable[[], T],
    revalidar: Callable[[], None],
    *,
    max_revalidacoes: int = 2,
) -> T:
    """Chama ``baixar`` e, a cada HTTP 401 (sessão sem captcha validado), revalida e repete.

    Outro erro HTTP propaga como veio, e o erro de ``revalidar`` também. O
    401 depois de ``max_revalidacoes`` revalidações sobe como veio: é a
    sessão do captcha, e não uma credencial de quem usa, e a matriz de falhas
    o trata como falha da página ou do número (``http_401``).
    """
    for tentativa in range(max_revalidacoes + 1):
        try:
            return baixar()
        except requests.HTTPError as exc:
            if not e_status(exc, STATUS_SESSAO_EXPIRADA):
                raise
            if tentativa == max_revalidacoes:
                raise
            logger.info("TJMG: sessao do captcha expirou (HTTP 401); revalidando.")
            revalidar()
    raise AssertionError("unreachable")  # pragma: no cover - o laço sai por return ou raise
