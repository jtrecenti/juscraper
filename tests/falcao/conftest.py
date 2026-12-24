"""Fixtures comuns aos contratos do Falcao."""
import pytest

import juscraper as jus


@pytest.fixture
def falcao():
    """Raspador do Falcao sem log e sem espera entre requisições."""
    return jus.scraper("falcao", verbose=0, sleep_time=0)
