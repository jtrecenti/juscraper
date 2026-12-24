"""Os pontos que classificam pela matriz de falhas, comuns ao contrato e ao gate.

``tests/test_matriz_de_falhas.py`` roda cada ponto com cada amostra, e
``tests/test_matriz_de_falhas_gates.py`` confere que todo ``except`` que classifica está em :data:`PONTOS`.
"""
from __future__ import annotations

from tests import _pontos_de_falha_agregadores, _pontos_de_falha_core, _pontos_de_falha_tribunais
from tests._amostras_de_falha import Ponto

HARNESSES = (_pontos_de_falha_core, _pontos_de_falha_agregadores, _pontos_de_falha_tribunais)
PONTOS: dict[str, Ponto] = {nome: ponto for modulo in HARNESSES for nome, ponto in modulo.PONTOS.items()}
"""Cada ``except`` que classifica (``"<módulo>:<função qualificada>"``) e o harness dele."""
