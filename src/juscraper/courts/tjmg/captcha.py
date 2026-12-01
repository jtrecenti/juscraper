"""Captcha numérico dos portais do TJMG e a revalidação da sessão no HTTP 401.

Dois portais do TJMG pedem o mesmo captcha: a jurisprudência
(``www5.tjmg.jus.br/jurisprudencia``, o ``cjsg``) e a consulta processual de
2a instância (``www4.tjmg.jus.br/juridico/sf``, o ``cposg``). Nos dois, a
imagem sai de ``captcha.svl`` (5 dígitos) e a resposta é validada pela ação DWR
``ValidacaoCaptchaAction.isCaptchaValid``, que marca a sessão do servidor como
validada. Muda a versão do DWR, e com ela o corpo do POST (:class:`PortalCaptcha`).

A validação expira, e o portal passa a responder HTTP 401 ao pedido que exige
sessão validada: no ``cjsg``, no meio da paginação (por volta da 15a página);
no ``cposg``, a partir do momento em que o portal começa a pedir o captcha, o
que ele faz só em parte do dia (o JavaScript da consulta pergunta antes a
``ValidacaoCaptchaAction.exibirCaptcha``). Quem baixa repete o pedido depois de
revalidar, por :func:`repetir_revalidando`.
"""
from __future__ import annotations

import logging
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

import requests

from juscraper.core.exceptions import CaptchaEsgotadoError
from juscraper.core.http import RequestFn

logger = logging.getLogger("juscraper.tjmg")

T = TypeVar("T")

STATUS_SESSAO_EXPIRADA = 401
"""Status com que os portais do TJMG recusam o pedido de uma sessão sem captcha validado."""

# Resposta do DWR à validação aceita, nas duas versões: ``('0','0',true)`` no
# DWR 2 (``www5``) e ``("0","0",true)`` no DWR 3 (``www4``).
_VALIDO_RE = re.compile(r"""\(\s*["']0["']\s*,\s*["']0["']\s*,\s*true\s*\)""")


@dataclass(frozen=True)
class PortalCaptcha:
    """Endereço e corpo DWR da validação do captcha num portal do TJMG.

    Attributes:
        base: Raiz da aplicação, onde ficam ``captcha.svl`` e ``dwr/``.
        corpo_dwr: Monta o corpo ``text/plain`` do POST DWR a partir do código
            lido na imagem e do ``JSESSIONID`` da sessão.
        perfil: Perfil HTTP das requisições da imagem e da validação.
        rotulo: Nome do portal nos avisos e nas mensagens de erro.
    """

    base: str
    corpo_dwr: Callable[[str, str], str]
    perfil: str
    rotulo: str

    @property
    def imagem_url(self) -> str:
        """URL da imagem do captcha (o servlet sorteia uma nova a cada pedido)."""
        return f"{self.base}/captcha.svl"

    @property
    def validar_url(self) -> str:
        """URL da chamada DWR que valida o código na sessão."""
        return f"{self.base}/dwr/call/plaincall/ValidacaoCaptchaAction.isCaptchaValid.dwr"


def resolver_captcha(
    request_fn: RequestFn,
    portal: PortalCaptcha,
    *,
    jsessionid: str = "",
    max_attempts: int = 3,
) -> bool:
    """Lê a imagem do captcha com o ``txtcaptcha`` e valida o código pelo DWR.

    Devolve ``True`` quando o portal aceita um código. A validação fica na
    sessão do servidor, e os pedidos seguintes da mesma sessão passam. As até
    ``max_attempts`` voltas são de leitura errada do OCR, cada uma com imagem
    nova, e não substituem o retry de transporte do perfil HTTP.

    Raises:
        RuntimeError: O pacote opcional ``txtcaptcha`` não está instalado.
    """
    try:
        import txtcaptcha  # noqa: PLC0415 - extra opcional
    except ImportError as exc:  # pragma: no cover - dependency check
        raise RuntimeError(
            "TJMG requires txtcaptcha to decode its image captcha. "
            "Install it with `pip install juscraper[tjmg]`."
        ) from exc

    for attempt in range(1, max_attempts + 1):
        img = request_fn("GET", f"{portal.imagem_url}?{time.time()}", perfil=portal.perfil).content
        with tempfile.NamedTemporaryFile(mode="wb", prefix="tjmg_captcha_", suffix=".png", delete=False) as f:
            f.write(img)
            tmp = Path(f.name)
        try:
            codes = txtcaptcha.decrypt([str(tmp)], mask="[0-9]", length=5)
        finally:
            tmp.unlink(missing_ok=True)
        code = codes[0] if isinstance(codes, list) else codes
        resp = request_fn(
            "POST",
            portal.validar_url,
            data=portal.corpo_dwr(code, jsessionid),
            headers={"Content-Type": "text/plain"},
            perfil=portal.perfil,
        )
        if _VALIDO_RE.search(resp.text):
            return True
        logger.warning("TJMG %s: captcha attempt %s failed (code=%s)", portal.rotulo, attempt, code)
    return False


def exigir_captcha(
    request_fn: RequestFn,
    portal: PortalCaptcha,
    *,
    jsessionid: str = "",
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

    Outro erro HTTP, e o 401 depois de ``max_revalidacoes`` revalidações,
    propagam como vieram; o erro de ``revalidar`` também.
    """
    for tentativa in range(max_revalidacoes + 1):
        try:
            return baixar()
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status != STATUS_SESSAO_EXPIRADA or tentativa == max_revalidacoes:
                raise
            logger.info("TJMG: sessao do captcha expirou (HTTP 401); revalidando.")
            revalidar()
    raise AssertionError("unreachable")  # pragma: no cover
