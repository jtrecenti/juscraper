"""Credencial do SSO do PJe e leitura da validade dos JWTs."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import jwt

# Folga antes do ``exp``: um token que vence durante a requisicao chegaria
# vencido ao servidor, entao a renovacao acontece um pouco antes.
MARGEM_RENOVACAO = 30.0


@dataclass
class CredencialPdpj:
    """Par de tokens do SSO do PJe; ``refresh_token`` é ``None`` quando o access veio de fora do OAuth."""

    # ``repr=False``: o repr aparece em traceback com variaveis locais
    # (``pytest -l``, Sentry, IPython verboso) e nao pode levar o token.
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)


def ler_exp(token: str) -> float | None:
    """Devolve o claim ``exp`` do JWT, ou ``None`` quando ele não existe.

    Raises:
        jwt.InvalidTokenError: Quando ``token`` não é um JWT estrutural.
    """
    # Sem conferir a assinatura, o PyJWT (>= 2.10.1) ignora ``algorithms`` e
    # desliga as conferencias de ``exp`` e ``aud``: o token vencido ainda e lido.
    # So o ``exp`` e lido, para decidir quando renovar; quem valida o token e o
    # servidor.
    claims = jwt.decode(
        token,
        options={"verify_signature": False},  # nosemgrep: unverified-jwt-decode  # só lê o exp; o servidor valida
    )
    exp = claims.get("exp")
    return float(exp) if isinstance(exp, (int, float)) else None


def vigente(token: str, margem: float = 0.0) -> bool:
    """Diz se o token ainda vale por mais ``margem`` segundos; sem ``exp`` ou não JWT, conta como vigente.

    Para token que não é JWT, quem decide a validade é o SSO ao receber o POST.
    """
    try:
        exp = ler_exp(token)
    except jwt.InvalidTokenError:
        return True
    return exp is None or exp - margem > time.time()


def utilizavel(credencial: CredencialPdpj) -> bool:
    """Diz se a credencial serve sem novo login: access JWT vigente, ou refresh vigente para renová-lo."""
    try:
        ler_exp(credencial.access_token)
    except jwt.InvalidTokenError:
        return False
    if vigente(credencial.access_token):
        return True
    return credencial.refresh_token is not None and vigente(credencial.refresh_token)
