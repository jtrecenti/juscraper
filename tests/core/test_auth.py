"""Testes de ``juscraper.core.auth.validar_jwt``, usado pelo ``auth()`` do JusBR e do PDPJ."""
from __future__ import annotations

import jwt
import pytest

from juscraper.core.auth import validar_jwt
from tests._helpers import jwt_de_teste


def test_devolve_os_claims():
    token = jwt_de_teste()

    assert validar_jwt(token) == {"sub": "tester", "exp": 9999999999}


def test_aceita_token_com_audiencia():
    """O token do SSO traz ``aud``; sem a chave pública, a audiência não é conferida."""
    token = jwt_de_teste(aud="portal-pdpj")

    assert validar_jwt(token) == {"sub": "tester", "aud": "portal-pdpj", "exp": 9999999999}


def test_token_vencido():
    token = jwt_de_teste(exp=0)

    with pytest.raises(ValueError, match=r"^Token JWT expirado\.$") as erro:
        validar_jwt(token)
    assert isinstance(erro.value.__cause__, jwt.ExpiredSignatureError)


def test_token_malformado():
    with pytest.raises(ValueError, match=r"^Token JWT inválido: ") as erro:
        validar_jwt("not-a-jwt")
    assert isinstance(erro.value.__cause__, jwt.InvalidTokenError)


def test_token_sem_exp_e_aceito():
    token = jwt_de_teste(exp=None)

    assert validar_jwt(token) == {"sub": "tester"}


def test_assinatura_nao_e_verificada():
    token = jwt.encode({"sub": "tester"}, "outra-chave-de-32-bytes-ou-mais-aqui", algorithm="HS256")

    assert validar_jwt(token)["sub"] == "tester"
