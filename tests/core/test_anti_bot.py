"""Detecção do 403 da Akamai e do desafio do F5 em :mod:`juscraper.core.anti_bot`.

O ``Access Denied`` (``AKAMAI_ACCESS_DENIED``) veio dos TRFs; a página do
sensor de bot (``tests/trf3/samples/cpopg/akamai_403.html``), da API do TRF3.
Os desafios do F5 (TSPD), do TRF6 e do TJRO.
"""
from __future__ import annotations

import pytest

from juscraper.core.anti_bot import check_bot_challenge, conferir_desafio_f5, guarda_akamai
from juscraper.core.exceptions import BotChallengeBlockedError, DesafioF5Error
from tests._helpers import AKAMAI_ACCESS_DENIED, AKAMAI_SENSOR_403, load_sample_bytes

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


# Os desafios do F5 (TSPD) gravados de cada portal que os serviu, com HTTP 200.
DESAFIOS_F5 = [("trf6", "cpopg/form_desafio_f5.html"), ("tjro", "cjsg/desafio_f5.html")]


@pytest.mark.parametrize(("tribunal", "sample"), DESAFIOS_F5, ids=[t for t, _ in DESAFIOS_F5])
def test_conferir_desafio_f5_reconhece_o_desafio_de_cada_portal(tribunal: str, sample: str) -> None:
    """O desafio sai como ``DesafioF5Error``, com o bot manager, a URL e a dica do tribunal no fim."""
    resp = _FakeResp(200, load_sample_bytes(tribunal, sample))
    with pytest.raises(DesafioF5Error) as exc_info:
        conferir_desafio_f5(resp, tribunal.upper(), "Dica do tribunal.")  # type: ignore[arg-type]
    erro = exc_info.value
    assert isinstance(erro, BotChallengeBlockedError)
    assert (erro.tribunal, erro.url, erro.bot_manager) == (tribunal.upper(), resp.url, "F5")
    mensagem = str(erro)
    assert mensagem.startswith(f"O bot manager (F5) do {tribunal.upper()} serviu um desafio JavaScript em {resp.url}")
    assert mensagem.endswith("Dica do tribunal.")
    assert "403" not in mensagem


@pytest.mark.parametrize("sample", ["cpopg/form_initial.html", "cpopg/peca.html"])
def test_conferir_desafio_f5_deixa_passar_a_pagina_com_o_script_do_tspd(sample: str) -> None:
    """As páginas normais do TRF5, atrás do F5, carregam ``/TSPD/`` sem o ``window["bobcmn"]`` do desafio."""
    corpo = load_sample_bytes("trf5", sample)
    assert b"/TSPD/" in corpo
    conferir_desafio_f5(_FakeResp(200, corpo), "TRF5", "Dica.")  # type: ignore[arg-type]
