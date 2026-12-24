"""Fixtures dos testes do TJGO."""
import pytest

from tests._helpers import trocar_o_chrome_dos_tokens


@pytest.fixture
def tokens(mocker):
    """Troca o Chrome por um de tokens numerados (:func:`~tests._helpers.trocar_o_chrome_dos_tokens`)."""
    return trocar_o_chrome_dos_tokens(mocker)
