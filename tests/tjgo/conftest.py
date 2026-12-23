"""Fixtures dos testes do TJGO."""
from contextlib import contextmanager
from itertools import count

import pytest

from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts.tjgo import client
from juscraper.courts.tjgo.turnstile import TokensDoTurnstile


@pytest.fixture(autouse=True)
def _intervalo_novo(monkeypatch):
    """O intervalo entre os tokens é da classe: sem isto, um teste esperaria pelo token do anterior."""
    monkeypatch.setattr(TokensDoTurnstile, "_intervalo_entre_tokens", IntervaloEntrePedidos())


@pytest.fixture
def tokens(mocker):
    """Troca o Chrome por um gerador de tokens numerados; devolve o ``navegador`` de cada coleta que pediu token.

    O gerador falso devolve ``token-1``, ``token-2``... Como o Chrome de
    verdade, que só abre no primeiro token, a coleta que não pede token não
    aparece na lista.
    """
    chamadas = []

    @contextmanager
    def falso(captcha, *, navegador=None):
        assert captcha.fonte == "TJGO"
        numeros = count(1)

        def gerar():
            numero = next(numeros)
            if numero == 1:
                chamadas.append(navegador)
            return f"token-{numero}"

        yield gerar

    mocker.patch.object(client, "gerador_de_token", side_effect=falso)
    return chamadas
