"""Marca dos testes que gravam e leem a pasta de ``retomada=`` em Parquet.

A perna do piso do pandas no CI (``pandas==2.0.*`` com ``numpy<2``) não
carrega o pyarrow 23, que exige o numpy 2; o extra ``retomada`` exige o
numpy 2 e o pandas 2.2.2. Ali esses testes ficam de fora; nas demais pernas,
com o extra ``dev``, rodam.
"""
from __future__ import annotations

from importlib import import_module

import pytest


def _pyarrow_carrega() -> bool:
    try:
        import_module("pyarrow")
    except ImportError:
        return False
    return True


requer_pyarrow = pytest.mark.skipif(
    not _pyarrow_carrega(), reason="pyarrow não carrega (piso do pandas com numpy<2): fora do extra retomada"
)
