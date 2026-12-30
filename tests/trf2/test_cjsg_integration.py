"""Testes ao vivo do ``cjsg`` e do inteiro teor do TRF2 (``tests/_eproc_integracao.py``)."""
from __future__ import annotations

import pytest

from juscraper.courts.trf2.client import TRF2Scraper
from tests._eproc_integracao import CJSGDoEprocNoTRF


@pytest.mark.integration
class TestCJSGTRF2(CJSGDoEprocNoTRF):
    """Tests for cjsg of TRF2."""

    raspador = TRF2Scraper
