"""Fixtures compartilhadas pelos testes offline do TRF6."""
from __future__ import annotations

import pytest

from juscraper.courts.trf6 import download
from tests.trf6._mock import FAKE_CAPTCHA


@pytest.fixture
def fake_captcha_solver(monkeypatch: pytest.MonkeyPatch) -> str:
    """Troca o solver do ``txtcaptcha`` por um que sempre responde ``FAKE_CAPTCHA``."""
    monkeypatch.setattr(download, "solve_captcha", lambda _b64: FAKE_CAPTCHA)
    return FAKE_CAPTCHA
