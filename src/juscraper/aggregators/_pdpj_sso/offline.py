"""Token offline do SSO do PJe, pedido com a sessão do login ainda viva.

O refresh token que o portal entrega é ``typ=Refresh`` e morre com a sessão do
SSO: nas medições de 22 a 24/12/2026, a renovação tentada com 9,8 h de login
falhou, e com 12 h o SSO já respondia ``login_required``. Com a sessão viva, os cookies do SSO pedem
um código de autorização com ``prompt=none`` e o escopo ``offline_access``, sem
nova tela de login; trocado o código, vem um access de 8 h e um refresh
``typ=Offline``, sem ``exp``, que renovou com 12,25 h, 24,4 h e 51,6 h e só
deixa de valer quando revogado (``renovacao.revogar``).
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
import requests

from ...core.corpo_json import corpo_json_objeto
from ...core.sessao import CompressaoNaoSuportadaError, nova_sessao
from .credencial import CredencialPdpj
from .renovacao import CLIENT_ID, URL_EMISSAO, URL_SSO

URL_AUTORIZACAO = f"{URL_SSO}/auth"
# Os cookies da sessao do SSO ficam neste caminho (``KEYCLOAK_IDENTITY`` e afins).
URL_COOKIES_SSO = "https://sso.cloud.pje.jus.br/auth/realms/pje/"
# O endereco de volta que o cliente do portal aceita; o codigo vem na query dele.
REDIRECT_URI = "https://portaldeservicos.pdpj.jus.br/consulta"
ESCOPO_OFFLINE = "openid offline_access"
# ``typ`` do refresh token que nao morre com a sessao do SSO.
TIPO_OFFLINE = "Offline"


class TokenOfflineError(RuntimeError):
    """O SSO não entregou o token offline; a mensagem diz o motivo, sem token nem código."""


def pedir_token_offline(cookies: Iterable[Mapping[str, Any]], timeout: float = 30.0) -> CredencialPdpj:
    """Pede ao SSO, com os cookies da sessão do login, o access e o refresh offline.

    Args:
        cookies: Cookies do SSO, no formato de ``BrowserContext.cookies()`` do
            Playwright (``name``, ``value``, ``domain`` e ``path``).
        timeout: Prazo de cada pedido, em segundos.

    Returns:
        Access token de 8 h e refresh token ``typ=Offline``.

    Raises:
        TokenOfflineError: Quando o SSO não responde, recusa o pedido (a sessão
            acabou: ``login_required``), recusa a troca do código ou não concede
            o acesso offline.
    """
    verificador = secrets.token_urlsafe(64)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    estado = secrets.token_urlsafe(16)
    jarra = requests.cookies.RequestsCookieJar()
    for cookie in cookies:
        jarra.set(cookie["name"], cookie["value"], domain=cookie.get("domain", ""), path=cookie.get("path", "/"))
    try:
        with nova_sessao() as sessao:
            resposta = sessao.get(
                URL_AUTORIZACAO,
                params={
                    "client_id": CLIENT_ID,
                    "redirect_uri": REDIRECT_URI,
                    "response_type": "code",
                    "response_mode": "query",
                    "scope": ESCOPO_OFFLINE,
                    "prompt": "none",
                    "state": estado,
                    "nonce": secrets.token_urlsafe(16),
                    "code_challenge": desafio,
                    "code_challenge_method": "S256",
                },
                cookies=jarra,
                allow_redirects=False,
                timeout=timeout,
            )
            codigo = _codigo_do_redirecionamento(resposta, estado)
            troca = sessao.post(
                URL_EMISSAO,
                data={
                    "grant_type": "authorization_code",
                    "code": codigo,
                    "redirect_uri": REDIRECT_URI,
                    "client_id": CLIENT_ID,
                    "code_verifier": verificador,
                },
                timeout=timeout,
            )
    except (requests.RequestException, CompressaoNaoSuportadaError) as exc:
        raise TokenOfflineError(f"o SSO do PJe nao respondeu ({type(exc).__name__})") from exc
    return _credencial_da_troca(troca)


def _codigo_do_redirecionamento(resposta: requests.Response, estado: str) -> str:
    """O código de autorização do ``Location`` que o SSO devolve; o erro dele vira :class:`TokenOfflineError`."""
    destino = resposta.headers.get("location", "") if resposta.is_redirect else ""
    if not destino:
        raise TokenOfflineError(f"o SSO do PJe respondeu HTTP {resposta.status_code} sem redirecionar ao portal")
    query = parse_qs(urlparse(destino).query)
    erro = query.get("error", [""])[0]
    if erro == "login_required":
        raise TokenOfflineError("a sessao do SSO do PJe ja nao estava ativa (login_required)")
    if erro:
        raise TokenOfflineError(f"o SSO do PJe recusou o pedido ({erro})")
    if query.get("state", [""])[0] != estado:
        raise TokenOfflineError("o SSO do PJe respondeu a outro pedido (state diferente)")
    codigo = query.get("code", [""])[0]
    if not codigo:
        raise TokenOfflineError("o SSO do PJe redirecionou ao portal sem o codigo de autorizacao")
    return codigo


def _credencial_da_troca(resposta: requests.Response) -> CredencialPdpj:
    """A credencial da troca do código, conferido que o refresh é offline."""
    dados = corpo_json_objeto(resposta)
    if not resposta.ok:
        erro = dados.get("error")
        detalhe = f", {erro}" if isinstance(erro, str) and erro else ""
        raise TokenOfflineError(f"o SSO do PJe recusou a troca do codigo (HTTP {resposta.status_code}{detalhe})")
    access, refresh = dados.get("access_token"), dados.get("refresh_token")
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise TokenOfflineError("o SSO do PJe trocou o codigo sem devolver access e refresh token")
    tipo = _tipo_do_token(refresh)
    if tipo != TIPO_OFFLINE:
        # Sem o escopo ``offline_access`` concedido, o refresh seria o comum, que
        # morre com a sessao: devolve-lo faria a pessoa contar com um login longo.
        raise TokenOfflineError(
            f"o SSO do PJe nao concedeu o acesso offline (refresh do tipo {tipo or 'desconhecido'})"
        )
    return CredencialPdpj(access, refresh)


def _tipo_do_token(token: str) -> str | None:
    """O claim ``typ`` do JWT, ou ``None`` quando ele falta ou o token não é JWT."""
    try:
        claims = jwt.decode(
            token,
            options={"verify_signature": False},  # nosemgrep: unverified-jwt-decode  # só lê o typ; o SSO valida
        )
    except jwt.InvalidTokenError:
        return None
    tipo = claims.get("typ")
    return tipo if isinstance(tipo, str) else None
