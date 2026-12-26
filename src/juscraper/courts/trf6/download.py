"""Camada HTTP da consulta pública do eproc do TRF6.

Um ``cpopg`` é o ``GET`` do formulário (com o captcha embutido em base64), a
leitura do captcha e o ``POST`` da busca. O ``POST`` segue o 302 até o detalhe
quando o CNJ tem processo; sem processo, volta o formulário; com o captcha
errado, o formulário com o aviso em ``txaInfraValidacao``. O detalhe só traz os
10 últimos eventos; o link do fim dele abre a mesma página com todos, na mesma
sessão e sem captcha. As páginas vêm em latin-1.
"""
from __future__ import annotations

import base64
import logging
import re
from urllib.parse import urljoin

import numpy as np
import requests

from ...core.anti_bot import conferir_desafio_f5
from ...core.captcha import decifrar_captcha
from ...core.exceptions import CaptchaEsgotadoError
from ...core.http import USER_AGENT_DO_JUSCRAPER
from ...utils.pagination import PaginaEsperada, exigir_pagina

logger = logging.getLogger("juscraper.trf6.download")

BASE_URL = "https://eproc1g.trf6.jus.br/eproc/"
GET_PATH = "externo_controlador.php?acao=processo_consulta_publica"
POST_PATH = (
    "externo_controlador.php?acao=processo_consulta_publica"
    "&acao_origem=principal&acao_retorno=processo_consulta_publica"
)

# User agent da biblioteca, não de navegador: o bot manager F5 do portal serve
# um desafio JavaScript no lugar do formulário a user agents ``Mozilla/...``.
HEADERS: dict[str, str] = {
    "User-Agent": USER_AGENT_DO_JUSCRAPER,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

# O captcha vem no próprio formulário, como PNG em base64 em ``lblInfraCaptcha``.
_CAPTCHA_RE = re.compile(
    r'id="lblInfraCaptcha"[^>]*>\s*<img\s+src="data:image/png;base64,([^"]+)"',
    re.DOTALL,
)

_DICA_DO_DESAFIO = (
    "No TRF6, o desafio sai para user agents de navegador: confira se a sessão não recebeu um"
    " User-Agent desses, ou aguarde alguns minutos antes de tentar de novo."
)

# O captcha recusado vem num textarea oculto que o JS mostraria como alerta.
_CAPTCHA_ERROR_RE = re.compile(r"captcha\)\s*incorreto", re.IGNORECASE)

# "Clique aqui para listar todos os eventos", no fim do detalhe de mais de 10 eventos.
_LINK_DOS_EVENTOS_RE = re.compile(r'href="([^"]*\beventos=true\b[^"]*)"')


def _texto(resp: requests.Response) -> str:
    """Corpo latin-1 de ``resp``; levanta no status de erro e no desafio do F5."""
    resp.raise_for_status()
    conferir_desafio_f5(resp, "TRF6", _DICA_DO_DESAFIO)
    return resp.content.decode("latin-1")


def fetch_form(session: requests.Session, timeout: float | tuple[float, float] = 30.0) -> str:
    """``GET`` do formulário; devolve o texto latin-1, com o captcha embutido.

    Raises:
        DesafioF5Error: O portal serviu o desafio do F5 no lugar do formulário.
    """
    return _texto(session.get(BASE_URL + GET_PATH, timeout=timeout))


def extract_captcha_b64(form_html: str) -> str:
    """O PNG do captcha, em base64, do HTML do formulário; ``RuntimeError`` sem ele."""
    m = _CAPTCHA_RE.search(form_html)
    if not m:
        raise RuntimeError("TRF6: could not locate captcha image in form HTML")
    return m.group(1)


def solve_captcha(captcha_b64: str) -> str:
    """Decodifica o PNG do captcha e o lê com :func:`~juscraper.core.captcha.decifrar_captcha`.

    Raises:
        TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha`` não está instalado.
    """
    return decifrar_captcha(base64.b64decode(captcha_b64), tribunal="TRF6")


def build_search_payload(numero_processo: str, captcha_text: str) -> dict[str, str]:
    """Corpo do ``POST`` da busca de um CNJ.

    Os outros filtros vão vazios, como o formulário do eproc os envia: o backend
    os aceita vazios com os campos de controle (rádio/seleção) presentes.
    """
    return {
        "hdnInfraTipoPagina": "1",
        "txtNumProcesso": numero_processo,
        "txtNumChave": "",
        "txtNumChaveDocumento": "",
        "txtStrParte": "",
        "chkFonetica": "S",
        "rdoTipo": "CPF",
        "txtCpfCnpj": "",
        "txtStrOAB": "",
        "txtInfraCaptcha": captcha_text,
        "hdnInfraCaptcha": "0",
        "hdnInfraSelecoes": "Infra",
        "sbmNovo": "Consultar",
    }


def submit_search(
    session: requests.Session,
    payload: dict[str, str],
    timeout: float | tuple[float, float] = 30.0,
) -> str:
    """``POST`` da busca; devolve a resposta como texto latin-1.

    Raises:
        DesafioF5Error: O portal serviu o desafio do F5 no lugar da resposta.
    """
    return _texto(
        session.post(
            BASE_URL + POST_PATH,
            data=payload,
            timeout=timeout,
            headers={"Referer": BASE_URL + GET_PATH},
        )
    )


def is_captcha_error(response_html: str) -> bool:
    """``True`` quando a resposta diz que o captcha estava errado."""
    return bool(_CAPTCHA_ERROR_RE.search(response_html))


def is_detail_page(response_html: str) -> bool:
    """``True`` quando a resposta é o detalhe do processo (CNJ encontrado)."""
    # O detalhe reaproveita o layout do formulário: só o título e a capa juntos o distinguem.
    return (
        "Detalhes do Processo" in response_html
        and "Capa do Processo" in response_html
    )


DETALHE = PaginaEsperada(
    "TRF6",
    "cpopg",
    is_detail_page,
    "o detalhe do processo",
    "o portal devolveu outra página, como o formulário, o captcha recusado ou o desafio do F5",
)
"""O detalhe do processo, como :func:`is_detail_page` o reconhece; o ``cpopg_parse`` o confere."""


def link_dos_eventos(detalhe_html: str) -> str | None:
    """A URL da página com todos os eventos; ``None`` quando o detalhe já traz todos."""
    m = _LINK_DOS_EVENTOS_RE.search(detalhe_html)
    return urljoin(BASE_URL, m.group(1).replace("&amp;", "&")) if m else None


_TODOS_OS_EVENTOS = PaginaEsperada(
    "TRF6",
    "cpopg, lista completa de eventos",
    lambda html: is_detail_page(html) and link_dos_eventos(html) is None,
    "o detalhe do processo com todos os eventos",
    "o portal devolveu outra página, ou o detalhe ainda com o link para listar todos os eventos",
)


def fetch_todos_os_eventos(session: requests.Session, url: str, timeout: float | tuple[float, float] = 30.0) -> str:
    """``GET`` do :func:`link_dos_eventos`: o detalhe inteiro, com todos os eventos, numa página só.

    Raises:
        PaginaInesperadaError: A resposta não é o detalhe, ou ainda traz o link.
        DesafioF5Error: O portal serviu o desafio do F5 no lugar da resposta.
    """
    return exigir_pagina(_texto(session.get(url, timeout=timeout)), _TODOS_OS_EVENTOS)


def is_search_form(response_html: str) -> bool:
    """``True`` quando a resposta é o formulário de novo (CNJ sem processo).

    Só o formulário tem o ``<input name="txtNumProcesso">``; no detalhe, é o ``id`` do ``<dd>`` da capa.
    """
    return 'name="txtNumProcesso"' in response_html


def fetch_detail(
    session: requests.Session,
    numero_processo: str,
    *,
    max_captcha_attempts: int | np.integer = 3,
    timeout: float | tuple[float, float] = 30.0,
) -> str | None:
    """Consulta um CNJ resolvendo o captcha; cada tentativa pede um captcha novo, preso ao ``PHPSESSID``.

    Returns:
        O HTML do detalhe (latin-1), com os 10 últimos eventos, ou ``None`` quando o CNJ não tem processo.

    Raises:
        CaptchaEsgotadoError: O captcha foi recusado nas ``max_captcha_attempts`` tentativas.
        RuntimeError: A resposta não é o detalhe nem o formulário.
        DesafioF5Error: O portal serviu o desafio do F5.
    """
    last_err: str | None = None
    for attempt in range(1, max_captcha_attempts + 1):
        form_html = fetch_form(session, timeout=timeout)
        captcha_b64 = extract_captcha_b64(form_html)
        captcha_text = solve_captcha(captcha_b64)
        payload = build_search_payload(numero_processo, captcha_text)
        response = submit_search(session, payload, timeout=timeout)

        if is_detail_page(response):
            return response
        if is_captcha_error(response):
            last_err = f"captcha {captcha_text!r} rejected"
            logger.debug(
                "TRF6 attempt %d for %s: %s", attempt, numero_processo, last_err
            )
            continue
        # Sem erro de captcha e sem detalhe, o formulário: o CNJ não tem processo
        # na consulta pública (sigilo, arquivado, inválido).
        if is_search_form(response):
            return None
        raise RuntimeError(
            f"TRF6: a busca de {numero_processo!r} devolveu uma página que não é "
            "o detalhe do processo nem o formulário da consulta"
        )

    raise CaptchaEsgotadoError(
        f"TRF6: captcha solver failed {max_captcha_attempts} times for "
        f"{numero_processo!r} (last attempt: {last_err})"
    )
