"""Validação local dos tokens do SSO do PJe para JusBR e PDPJ."""
from __future__ import annotations

from typing import Any

import jwt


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
            options={"verify_signature": False, "verify_aud": False, "verify_exp": True},
            algorithms=["RS256", "HS256", "ES256", "none"],
        )
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token JWT expirado.") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError(f"Token JWT inválido: {exc}") from exc
    return claims
