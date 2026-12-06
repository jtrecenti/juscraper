"""Detecção do 403 da Akamai em :mod:`juscraper.core.anti_bot`.

O ``Access Denied`` (``AKAMAI_ACCESS_DENIED``) veio dos TRFs; a página do
sensor de bot (``tests/trf3/samples/cpopg/akamai_403.html``), da API do TRF3.
"""
from __future__ import annotations

import pytest

from juscraper.core.anti_bot import check_bot_challenge, guarda_akamai
from juscraper.core.exceptions import BotChallengeBlockedError
from tests._helpers import AKAMAI_ACCESS_DENIED, AKAMAI_SENSOR_403

_NGINX_403 = b"<html><head><title>403 Forbidden</title></head><body>nginx</body></html>"


class _FakeResp:
    def __init__(self, status_code: int, content: bytes, url: str = "https://example.com/x") -> None:
        self.status_code = status_code
        self.content = content
        self.url = url


def test_akamai_block_raises_dedicated_exception() -> None:
    """403 ``Access Denied`` (Akamai) vira ``BotChallengeBlockedError`` com a referência."""
    resp = _FakeResp(403, AKAMAI_ACCESS_DENIED)
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        check_bot_challenge(resp, "TRF1")  # type: ignore[arg-type]
    err = exc_info.value
    assert err.tribunal == "TRF1"
    assert err.reference == "18.27f62917.1779623119.a59b1f4c"
    msg = str(err)
    assert "aguarde" in msg
    assert "VPN" in msg or "hotspot" in msg


def test_check_bot_challenge_ignores_legitimate_403() -> None:
    """403 sem ``Access Denied`` segue para ``raise_for_status``."""
    check_bot_challenge(_FakeResp(403, b"<html>403 - not authorized</html>"), "TRF1")  # type: ignore[arg-type]


def test_check_bot_challenge_ignores_non_403() -> None:
    """Só 403 dispara a detecção."""
    check_bot_challenge(_FakeResp(500, b"Access Denied"), "TRF1")  # type: ignore[arg-type]


def test_check_bot_challenge_nao_reconhece_o_sensor() -> None:
    """A página do sensor não traz ``Access Denied``: só a guarda ampliada a reconhece."""
    check_bot_challenge(_FakeResp(403, AKAMAI_SENSOR_403), "TRF3")  # type: ignore[arg-type]


@pytest.mark.parametrize("corpo", [AKAMAI_ACCESS_DENIED, AKAMAI_SENSOR_403], ids=["access_denied", "sensor"])
def test_guarda_akamai_reconhece_os_dois_403(corpo: bytes) -> None:
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        guarda_akamai(_FakeResp(403, corpo), "TRF3")  # type: ignore[arg-type]
    assert exc_info.value.tribunal == "TRF3"


@pytest.mark.parametrize(
    ("status", "corpo"), [(403, _NGINX_403), (200, AKAMAI_SENSOR_403)], ids=["403_sem_marca", "sensor_sem_403"],
)
def test_guarda_akamai_deixa_passar_o_resto(status: int, corpo: bytes) -> None:
    guarda_akamai(_FakeResp(status, corpo), "TRF3")  # type: ignore[arg-type]
