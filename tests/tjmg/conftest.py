"""Fixtures dos contratos do TJMG."""
from __future__ import annotations

import pytest

from juscraper.courts.tjmg import cposg_download


@pytest.fixture
def um_por_pedido(monkeypatch: pytest.MonkeyPatch) -> None:
    """Consulta de um número por pedido, a do lote que falha, para os testes com uma rota simulada por número."""
    monkeypatch.setattr(cposg_download, "NUMEROS_POR_PEDIDO", 1)
