"""Testes ao vivo do ``cjsg`` e do inteiro teor do TRF4 (``tests/_eproc_integracao.py``)."""
from __future__ import annotations

import pytest

from juscraper.courts.trf4.client import TRF4Scraper
from tests._eproc_integracao import CJSGDoEprocNoTRF


@pytest.mark.integration
class TestCJSGTRF4(CJSGDoEprocNoTRF):
    """Tests for cjsg of TRF4."""

    raspador = TRF4Scraper
