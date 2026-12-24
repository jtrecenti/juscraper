"""Leitura do corpo JSON: ``exigir_json`` e ``corpo_json``.

O ``.json()`` cru solta ``requests.JSONDecodeError`` sem URL nem corpo quando
um 200 traz HTML (manutenção, proxy, WAF). A leitura passa pelos helpers de
:mod:`juscraper.core.corpo_json`: ``exigir_json`` levanta
``InvalidJSONResponseError`` com o contexto, e ``corpo_json`` devolve ``None``
para a conferência da página (``exigir_pagina``) levantar com página e URL.
A regra que impede ``.json()`` cru em ``src/`` fica em ``tests/core/test_leitura_json_gates.py``.
"""
from __future__ import annotations

import pytest
import requests

from juscraper.core.corpo_json import corpo_json, corpo_json_objeto, exigir_json
from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.core.failures import motivo_falha
from tests._helpers import resposta_falsa

URL = "https://portal.test/api/busca"
HTML = "<html><body>Sistema em manutencao</body></html>"


def _resposta(corpo: str, *, content_type: str = "text/html", status: int = 200) -> requests.Response:
    return resposta_falsa(corpo, status, headers={"Content-Type": content_type}, url=URL, encoding="utf-8")


def test_exigir_json_devolve_o_corpo():
    assert exigir_json(_resposta('{"a": [1]}', content_type="application/json")) == {"a": [1]}


def test_exigir_json_levanta_com_url_status_e_corpo():
    resposta = _resposta(HTML)

    with pytest.raises(InvalidJSONResponseError, match="Sistema em manutencao") as info:
        exigir_json(resposta)

    erro = info.value
    assert (erro.url, erro.status_code, erro.attempts, erro.content_type) == (URL, 200, 1, "text/html")
    assert erro.snippet == HTML
    assert isinstance(erro.__cause__, requests.JSONDecodeError)
    assert motivo_falha(erro) == "json_invalido"
    assert not erro.forma_errada
    assert str(erro).startswith(f"Resposta sem JSON válido em {URL} ")


@pytest.mark.parametrize(("corpo", "forma"), [("[1]", dict), ('{"a": 1}', list), ("null", dict), ("3", list)])
def test_exigir_json_fora_da_forma_diz_que_o_corpo_e_json(corpo, forma):
    """JSON válido em outra forma: mesmo tipo e ``motivo_falha``, mensagem de forma errada."""
    with pytest.raises(InvalidJSONResponseError) as info:
        exigir_json(_resposta(corpo, content_type="application/json"), forma)

    erro = info.value
    assert erro.forma_errada
    assert str(erro).startswith(f"Resposta JSON fora da forma esperada em {URL} ")
    assert erro.snippet == corpo
    assert erro.__cause__ is None
    assert motivo_falha(erro) == "json_invalido"


def test_exigir_json_aceita_a_url_montada_pelo_chamador():
    with pytest.raises(InvalidJSONResponseError) as info:
        exigir_json(_resposta(""), url="https://portal.test/pedida")
    assert info.value.url == "https://portal.test/pedida"


def test_corpo_json_devolve_none_no_que_nao_e_json():
    assert corpo_json(_resposta(HTML)) is None


def test_corpo_json_objeto_devolve_o_objeto():
    assert corpo_json_objeto(_resposta('{"detail": "limite de 250 por pagina"}')) == {
        "detail": "limite de 250 por pagina"
    }


@pytest.mark.parametrize(
    "corpo", [HTML, "", "[1, 2]", '"texto"', "null"], ids=["html", "vazio", "lista", "texto", "null"]
)
def test_corpo_json_objeto_devolve_vazio_no_que_nao_e_objeto(corpo):
    """O campo opcional do envelope sai ``None`` com ``.get``, sem ``isinstance`` em quem chama."""
    assert corpo_json_objeto(_resposta(corpo)) == {}


def test_da_resposta_corta_o_corpo_em_200_caracteres():
    erro = InvalidJSONResponseError.da_resposta(_resposta("x" * 500), attempts=3)
    assert erro.snippet == "x" * 200
    assert erro.attempts == 3
    assert erro.url == URL


def test_herda_de_value_error_como_o_json_decode_error():
    """Quem capturava o ``requests.JSONDecodeError`` com ``except ValueError`` continua capturando."""
    with pytest.raises(ValueError, match="Sistema em manutencao"):
        exigir_json(_resposta(HTML))


def test_fora_da_forma_traz_o_contexto_e_a_mensagem_de_forma():
    erro = InvalidJSONResponseError.fora_da_forma(_resposta('{"x": 1}', content_type="application/json"), url="u")

    assert erro.forma_errada
    assert (erro.url, erro.status_code, erro.attempts, erro.snippet) == ("u", 200, 1, '{"x": 1}')
    assert str(erro).startswith("Resposta JSON fora da forma esperada em u ")
