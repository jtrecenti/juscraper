"""Fixtures comuns aos contratos do Falcao."""
import pytest

import juscraper as jus


@pytest.fixture
def falcao():
    """Raspador do Falcao sem log e sem espera entre requisições."""
    return jus.scraper("falcao", verbose=0, sleep_time=0)


@pytest.fixture(autouse=True)
def _sem_tribunal_parado(monkeypatch):
    """Tira o aviso dos tribunais parados, que mudam com o tempo; ``tests/test_lacunas_da_busca.py`` o confere."""
    monkeypatch.setattr("juscraper.aggregators.falcao._avisos.LACUNAS", ())
