"""Corpo da busca enviado ao eproc do TRF6, desafio do F5 e entrega do captcha ao ``txtcaptcha``."""

from __future__ import annotations

import base64
import sys
import types
from pathlib import Path
from urllib.parse import parse_qsl

import pytest
import requests
import responses

import juscraper as jus
from juscraper.courts.trf6 import download
from juscraper.courts.trf6.download import DesafioF5Error, fetch_form, solve_captcha
from tests._helpers import load_sample_bytes

URL = "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php"
URL_DO_FORMULARIO = f"{URL}?acao=processo_consulta_publica"


@responses.activate
def test_corpo_da_busca_enviado_ao_eproc(monkeypatch: pytest.MonkeyPatch) -> None:
    """O POST leva o CNJ formatado, o captcha resolvido e os demais campos do formulário como o eproc espera."""
    monkeypatch.setattr(download, "solve_captcha", lambda _b64: "x7k2")
    responses.add(responses.GET, URL, body=load_sample_bytes("trf6", "cpopg/form_initial.html"))
    responses.add(responses.POST, URL, body=load_sample_bytes("trf6", "cpopg/detail_normal.html"))

    df = jus.scraper("trf6", sleep_time=0).cpopg("10052295520234063801")

    assert df["motivo_falha"].tolist() == [None]
    busca = responses.calls[1].request
    assert isinstance(busca.body, str)
    assert dict(parse_qsl(busca.body, keep_blank_values=True)) == {
        "hdnInfraTipoPagina": "1",
        "txtNumProcesso": "1005229-55.2023.4.06.3801",
        "txtNumChave": "",
        "txtNumChaveDocumento": "",
        "txtStrParte": "",
        "chkFonetica": "S",
        "rdoTipo": "CPF",
        "txtCpfCnpj": "",
        "txtStrOAB": "",
        "txtInfraCaptcha": "x7k2",
        "hdnInfraCaptcha": "0",
        "hdnInfraSelecoes": "Infra",
        "sbmNovo": "Consultar",
    }


@responses.activate
def test_desafio_f5_guarda_tribunal_url_e_bot_manager() -> None:
    responses.add(responses.GET, URL, body=load_sample_bytes("trf6", "cpopg/form_desafio_f5.html"))

    with pytest.raises(DesafioF5Error) as erro:
        fetch_form(requests.Session())

    assert (erro.value.tribunal, erro.value.url, erro.value.bot_manager) == ("TRF6", URL_DO_FORMULARIO, "F5")


def test_solve_captcha_entrega_o_png_ao_txtcaptcha_e_apaga_o_arquivo(monkeypatch: pytest.MonkeyPatch) -> None:
    """O ``txtcaptcha`` recebe o caminho de um PNG com os bytes da imagem; a resposta é a 1ª leitura."""
    vistos: list[tuple[str, bytes]] = []

    def decrypt(caminhos: list[str]) -> list[str]:
        (caminho,) = caminhos
        vistos.append((caminho, Path(caminho).read_bytes()))
        return ["ab12", "outra"]

    monkeypatch.setitem(sys.modules, "txtcaptcha", types.SimpleNamespace(decrypt=decrypt))
    png = b"\x89PNG\r\n\x1a\nimagem do captcha"

    assert solve_captcha(base64.b64encode(png).decode()) == "ab12"

    ((caminho, conteudo),) = vistos
    assert conteudo == png
    assert caminho.lower().endswith(".png")
    assert not Path(caminho).exists()
