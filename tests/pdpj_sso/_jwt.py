"""JWTs de teste para o SSO do PDPJ."""
import time

from tests._helpers import jwt_de_teste


def token(exp_em: float | None = 3600.0, **claims) -> str:
    """JWT de teste que vence ``exp_em`` segundos a partir de agora (``None`` = sem ``exp``)."""
    exp = None if exp_em is None else int(time.time() + exp_em)
    return jwt_de_teste(**{"exp": exp, **claims})
