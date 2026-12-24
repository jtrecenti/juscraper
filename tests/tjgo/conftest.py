"""Fixtures dos testes do TJGO."""
import pytest

from juscraper.courts.tjgo import client
from tests._helpers import trocar_o_gerador_de_tokens


@pytest.fixture
def tokens(mocker):
    """Troca o Chrome por um gerador de tokens numerados (:func:`~tests._helpers.trocar_o_gerador_de_tokens`)."""
    return trocar_o_gerador_de_tokens(mocker, client)
