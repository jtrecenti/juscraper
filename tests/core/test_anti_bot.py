"""Detecção do 403 da Akamai e dos desafios do Cloudflare e do F5 em :mod:`juscraper.core.anti_bot`.

O ``Access Denied`` (``AKAMAI_ACCESS_DENIED``) veio dos TRFs; a página do
sensor de bot (``tests/trf3/samples/cpopg/akamai_403.html``), da API do TRF3.
Os desafios do F5 (TSPD), do TRF6 e do TJRO.
"""
from __future__ import annotations

import pytest
import requests

from juscraper.core.anti_bot import (
    check_bot_challenge,
    conferir_desafio_cloudflare,
    conferir_desafio_f5,
    conferir_rejeicao_f5,
    guarda_akamai,
)
from juscraper.core.exceptions import BotChallengeBlockedError, DesafioF5Error
from tests._helpers import AKAMAI_ACCESS_DENIED, AKAMAI_SENSOR_403, load_sample_bytes, resposta_falsa
from tests.trf5._pje1x import REQUISICAO_REJEITADA

_NGINX_403 = b"<html><head><title>403 Forbidden</title></head><body>nginx</body></html>"


def _resposta(status_code: int, content: bytes, url: str = "https://example.com/x") -> requests.Response:
    return resposta_falsa(content, status_code, url=url)


def test_akamai_block_raises_dedicated_exception() -> None:
    """403 ``Access Denied`` (Akamai) vira ``BotChallengeBlockedError`` com a referência."""
    resp = _resposta(403, AKAMAI_ACCESS_DENIED)
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        check_bot_challenge(resp, "TRF1")
    err = exc_info.value
    assert err.tribunal == "TRF1"
    assert err.reference == "18.27f62917.1779623119.a59b1f4c"
    msg = str(err)
    assert "aguarde" in msg
    assert "VPN" in msg or "hotspot" in msg


def test_check_bot_challenge_ignores_legitimate_403() -> None:
    """403 sem ``Access Denied`` segue para ``raise_for_status``."""
    check_bot_challenge(_resposta(403, b"<html>403 - not authorized</html>"), "TRF1")


def test_check_bot_challenge_ignores_non_403() -> None:
    """Só 403 dispara a detecção."""
    check_bot_challenge(_resposta(500, b"Access Denied"), "TRF1")


def test_check_bot_challenge_nao_reconhece_o_sensor() -> None:
    """A página do sensor não traz ``Access Denied``: só a guarda ampliada a reconhece."""
    check_bot_challenge(_resposta(403, AKAMAI_SENSOR_403), "TRF3")


def test_guarda_akamai_reconhece_o_access_denied() -> None:
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        guarda_akamai(_resposta(403, AKAMAI_ACCESS_DENIED), "TRF3")
    assert exc_info.value.tribunal == "TRF3"


def test_sensor_da_akamai_manda_abrir_o_portal_e_nao_aguardar() -> None:
    """O sensor recusou o Chrome comum de IP residencial: a mensagem não é a do bloqueio do IP."""
    url = "https://pje1g-consultapublica.trf3.jus.br/v1/processos"
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        guarda_akamai(_resposta(403, AKAMAI_SENSOR_403, url), "TRF3")
    erro = exc_info.value
    assert (erro.tribunal, erro.url, erro.bot_manager, erro.reference) == ("TRF3", url, "Akamai", None)
    mensagem = str(erro)
    assert mensagem.startswith(f"O bot manager (Akamai) do TRF3 respondeu em {url} com a página do sensor de bot")
    assert "Abra o portal do TRF3 num navegador" in mensagem
    assert "aguardar alguns minutos ou trocar de IP não resolve" in mensagem


@pytest.mark.parametrize(
    ("status", "corpo"), [(403, _NGINX_403), (200, AKAMAI_SENSOR_403)], ids=["403_sem_marca", "sensor_sem_403"],
)
def test_guarda_akamai_deixa_passar_o_resto(status: int, corpo: bytes) -> None:
    guarda_akamai(_resposta(status, corpo), "TRF3")


@pytest.mark.parametrize(
    ("status", "ray_id", "sufixo"),
    [(403, "8f1e2d3c4b5a6978-GRU", " Ray ID: 8f1e2d3c4b5a6978-GRU."), (503, None, "")],
)
def test_desafio_do_cloudflare_diz_o_status_real_e_o_cloudflare(status: int, ray_id: str | None, sufixo: str) -> None:
    """A mensagem do desafio traz o HTTP que veio e o Cloudflare, não o 403 e o Akamai da mensagem padrão."""
    url = "https://example.com/x"
    cabecalhos = {"cf-mitigated": "challenge"} | ({"cf-ray": ray_id} if ray_id else {})
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        conferir_desafio_cloudflare(resposta_falsa(b"Just a moment...", status, headers=cabecalhos, url=url), "TRF1")

    erro = exc_info.value
    assert (erro.tribunal, erro.url, erro.bot_manager, erro.reference) == ("TRF1", url, "Cloudflare", ray_id)
    assert str(erro) == (
        f"O Cloudflare do TRF1 respondeu com um desafio (HTTP {status}) em {url}. "
        "O desafio só se resolve num navegador que executa JavaScript, o que o raspador não faz. "
        "Nenhuma saída foi conferida: aguardar, aumentar o sleep_time ou trocar de IP pode não bastar "
        "enquanto o Cloudflare desafiar essa conexão." + sufixo
    )


def test_conferir_desafio_cloudflare_deixa_passar_a_resposta_sem_o_cabecalho_do_desafio() -> None:
    """O ``cf-ray`` vem em toda resposta do Cloudflare: sozinho, com 403, não é desafio."""
    resp = resposta_falsa(b"Forbidden", 403, headers={"cf-ray": "8f1e2d3c4b5a6978-GRU"})
    conferir_desafio_cloudflare(resp, "TRF1")


# Os desafios do F5 (TSPD) gravados de cada portal que os serviu, com HTTP 200.
DESAFIOS_F5 = [("trf6", "cpopg/form_desafio_f5.html"), ("tjro", "cjsg/desafio_f5.html")]


@pytest.mark.parametrize(("tribunal", "sample"), DESAFIOS_F5, ids=[t for t, _ in DESAFIOS_F5])
def test_conferir_desafio_f5_reconhece_o_desafio_de_cada_portal(tribunal: str, sample: str) -> None:
    """O desafio sai como ``DesafioF5Error``, com o tribunal, a URL e a dica do tribunal no fim da mensagem."""
    resp = _resposta(200, load_sample_bytes(tribunal, sample))
    with pytest.raises(DesafioF5Error) as exc_info:
        conferir_desafio_f5(resp, tribunal.upper(), "Dica do tribunal.")
    erro = exc_info.value
    assert (erro.tribunal, erro.url, erro.bot_manager) == (tribunal.upper(), resp.url, "F5")
    assert str(erro).endswith("Dica do tribunal.")


@pytest.mark.parametrize("sample", ["cpopg/form_initial.html", "cpopg/peca.html"])
def test_conferir_desafio_f5_deixa_passar_a_pagina_com_o_script_do_tspd(sample: str) -> None:
    """As páginas normais do TRF5, atrás do F5, carregam ``/TSPD/`` sem o ``window["bobcmn"]`` do desafio."""
    corpo = load_sample_bytes("trf5", sample)
    assert b"/TSPD/" in corpo
    conferir_desafio_f5(_resposta(200, corpo), "TRF5", "Dica.")


@pytest.mark.parametrize(
    "corpo",
    [REQUISICAO_REJEITADA, REQUISICAO_REJEITADA.decode("latin-1").encode()],
    ids=["utf8", "utf8_codificado_duas_vezes"],
)
def test_conferir_rejeicao_f5_reconhece_a_pagina_e_guarda_o_support_id(corpo: bytes) -> None:
    resp = _resposta(200, corpo)
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        conferir_rejeicao_f5(resp, "TRF5")
    erro = exc_info.value
    assert (erro.tribunal, erro.url, erro.bot_manager, erro.reference) == (
        "TRF5", resp.url, "F5", "12312373896182551509",
    )


def test_conferir_rejeicao_f5_deixa_passar_o_titulo_sem_o_support_id() -> None:
    """Uma peça pode ter "Rejeitada" no título."""
    conferir_rejeicao_f5(_resposta(200, b"<title>Preliminar Rejeitada</title><p>Voto</p>"), "TRF5")
