"""Corpo da busca enviado ao eproc do TRF6, desafio do F5 e entrega do captcha ao ``txtcaptcha``."""

from __future__ import annotations

import base64
from urllib.parse import parse_qsl

import pytest
import requests
import responses

import juscraper as jus
from juscraper.courts.trf6 import download
from juscraper.courts.trf6.download import DesafioF5Error, fetch_form, solve_captcha
from tests.trf6._mock import GET_URL, busca, form

URL_DO_FORMULARIO = f"{GET_URL}?acao=processo_consulta_publica"


@responses.activate
def test_corpo_da_busca_enviado_ao_eproc(fake_captcha_solver: str) -> None:
    """O POST leva o CNJ formatado, o captcha resolvido e os demais campos do formulário como o eproc espera."""
    form()
    busca("cpopg/detail_normal.html")

    df = jus.scraper("trf6", sleep_time=0).cpopg("10052295520234063801")

    assert df["motivo_falha"].tolist() == [None]
    requisicao = responses.calls[1].request
    assert isinstance(requisicao.body, str)
    assert dict(parse_qsl(requisicao.body, keep_blank_values=True)) == {
        "hdnInfraTipoPagina": "1",
        "txtNumProcesso": "1005229-55.2023.4.06.3801",
        "txtNumChave": "",
        "txtNumChaveDocumento": "",
        "txtStrParte": "",
        "chkFonetica": "S",
        "rdoTipo": "CPF",
        "txtCpfCnpj": "",
        "txtStrOAB": "",
        "txtInfraCaptcha": fake_captcha_solver,
        "hdnInfraCaptcha": "0",
        "hdnInfraSelecoes": "Infra",
        "sbmNovo": "Consultar",
    }


@responses.activate
def test_desafio_f5_guarda_tribunal_url_e_bot_manager() -> None:
    form("cpopg/form_desafio_f5.html")

    with pytest.raises(DesafioF5Error) as erro:
        fetch_form(requests.Session())

    assert (erro.value.tribunal, erro.value.url, erro.value.bot_manager) == ("TRF6", URL_DO_FORMULARIO, "F5")


def test_solve_captcha_decodifica_o_base64_e_passa_o_erro_do_trf6(monkeypatch: pytest.MonkeyPatch) -> None:
    """O PNG sai do base64 para ``decifrar_captcha``, com o ``ImportError`` do TRF6 para o pacote ausente.

    O arquivo temporário seguro (#271) é conferido em ``tests/core/test_captcha.py``.
    """
    vistos: list[tuple[bytes, dict[str, object]]] = []

    def decifrar(png: bytes, **opcoes: object) -> str:
        vistos.append((png, opcoes))
        return "ab12"

    monkeypatch.setattr(download, "decifrar_captcha", decifrar)
    png = b"\x89PNG\r\n\x1a\nimagem do captcha"

    assert solve_captcha(base64.b64encode(png).decode()) == "ab12"

    ((recebido, opcoes),) = vistos
    assert recebido == png
    assert opcoes["prefixo"] == "trf6_captcha_"
    assert isinstance(opcoes["ausente"], ImportError)
