"""Validade dos tokens da credencial do PDPJ."""
import types

import pytest

from juscraper.aggregators._pdpj_sso import credencial
from juscraper.aggregators._pdpj_sso.credencial import MARGEM_RENOVACAO, ler_exp, vigente
from tests.pdpj_sso._jwt import token


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (token(3600), True),
        (token(-60), False),
        (token(None), True),
        # Refresh token que deixou de ser JWT: quem decide a validade é o SSO.
        ("refresh-opaco", True),
    ],
    ids=["futuro", "vencido", "sem-exp", "nao-jwt"],
)
def test_vigente(valor, esperado):
    assert vigente(valor) is esperado


def test_vigente_desconta_a_margem():
    quase_vencendo = token(MARGEM_RENOVACAO / 2)
    assert vigente(quase_vencendo)
    assert not vigente(quase_vencendo, MARGEM_RENOVACAO)


def test_ler_exp_aceita_token_com_audiencia_e_vencido():
    """Tokens do Keycloak trazem ``aud``; sem conferir a assinatura, nem ``aud`` nem ``exp`` sao conferidos."""
    assert ler_exp(token(None, exp=1000, aud="account")) == 1000.0


def test_ler_exp_de_token_sem_exp_e_none():
    assert ler_exp(token(None)) is None


@pytest.mark.parametrize(
    ("agora", "margem", "esperado"),
    [(999.5, None, True), (1000.0, None, False), (999.5, 1.0, False), (998.0, 1.0, True)],
    ids=["antes-do-exp", "no-exp", "dentro-da-margem", "fora-da-margem"],
)
def test_vigente_no_limite(monkeypatch, agora, margem, esperado):
    """Vale enquanto ``exp - margem`` esta no futuro; sem ``margem``, ela e zero."""
    monkeypatch.setattr(credencial, "time", types.SimpleNamespace(time=lambda: agora))
    valor = token(None, exp=1000)
    assert (vigente(valor) if margem is None else vigente(valor, margem)) is esperado
