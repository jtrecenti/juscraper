"""Validação local dos tokens do SSO do PJe para JusBR e PDPJ."""
from __future__ import annotations

from typing import Any

from juscraper.common.sob_demanda import jwt


def validar_jwt(token: str) -> dict[str, Any]:
    """Lê o JWT sem o prefixo ``Bearer`` e devolve os dados antes de ``auth`` substituir a credencial.

    Sem a chave pública do emissor, não verifica a assinatura. O PyJWT
    exige ``verify_exp=True`` nesse modo para conferir a validade quando
    ``exp`` está presente. Tokens sem ``exp`` são aceitos.

    Raises:
        ValueError: Token malformado ou expirado. A sessão mantém a credencial anterior.
    """
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            options={
                # Sem a chave pública não há assinatura a conferir; o SSO a confere ao receber o token.
                "verify_signature": False,  # nosemgrep: unverified-jwt-decode
                "verify_aud": False,
                "verify_exp": True,
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token JWT expirado.") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError(f"Token JWT inválido: {exc}") from exc
    return claims
