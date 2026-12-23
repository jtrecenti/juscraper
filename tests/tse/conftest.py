"""Fixtures dos testes do TSE."""
import pytest

from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts.tse.client import TSEScraper


@pytest.fixture(autouse=True)
def _intervalo_novo(monkeypatch):
    """O intervalo de inteiro teor é da classe: sem isto, um teste esperaria pelo pedido do anterior."""
    monkeypatch.setattr(TSEScraper, "_intervalo_inteiro_teor", IntervaloEntrePedidos())
