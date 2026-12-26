"""Testes granulares para ``juscraper.aggregators.jusbr.download``.

Cada ``fetch_*`` recebe um ``request_fn`` (callable equivalente a
``HTTPScraper._request_with_retry``) e propaga o erro dele: quem decide entre
linha de falha e interrupção do lote é o client. A única exceção é o 404 da
listagem que nega o processo, que vira lista vazia. O happy path também é validado para evitar
regressão no parse mínimo (`response.json()` / `response.content.decode("utf-8")`).
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
import requests

from juscraper.aggregators.jusbr.download import (
    USER_AGENT,
    fetch_document_binary,
    fetch_document_text,
    fetch_process_details,
    fetch_process_list,
)
from juscraper.core.exceptions import InvalidJSONResponseError, RetryExhaustedError
from tests._helpers import erro_http, resposta_falsa
from tests.jusbr._raspador import PROCESSO_INEXISTENTE

BASE_API_URL_V2 = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
BASE_API_URL_V1_DOCS = (
    "https://api-processo.data-lake.pdpj.jus.br/processo-api/api/v1/processos/"
)
CNJ = "12345678901234567890"
DOC_ID = "abc-uuid"


def _json_response(payload) -> requests.Response:
    # ``json.dumps``, e não o ``dict``/``list`` direto: os casos de forma errada mandam escalares.
    return resposta_falsa(json.dumps(payload), headers={"Content-Type": "application/json"})


def _processo_inexistente() -> requests.HTTPError:
    return requests.HTTPError("404 Error", response=resposta_falsa(json.dumps(PROCESSO_INEXISTENTE), status=404))


_ERROS_PROPAGADOS = [
    RetryExhaustedError(503, 3),
    requests.Timeout("lento"),
    requests.ConnectionError("fora do ar"),
    erro_http(401),
    erro_http(403),
    erro_http(404),
    erro_http(500),
]

_FETCHES = [
    pytest.param(fetch_process_details, (CNJ, BASE_API_URL_V2), id="details"),
    pytest.param(fetch_document_text, (CNJ, DOC_ID, BASE_API_URL_V1_DOCS), id="texto"),
    pytest.param(fetch_document_binary, (CNJ, DOC_ID, BASE_API_URL_V2), id="binario"),
]


# ---------------------------------------------------------------------------
# Nenhum fetch_* absorve erro: o client decide entre linha de falha e 401
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("erro", _ERROS_PROPAGADOS, ids=lambda e: type(e).__name__)
@pytest.mark.parametrize(("fetch_fn", "extra_args"), [
    pytest.param(fetch_process_list, (CNJ, BASE_API_URL_V2), id="lista"), *_FETCHES,
])
def test_fetch_propaga_erro_do_request_fn(fetch_fn, extra_args, erro):
    request_fn = MagicMock(side_effect=erro)
    with pytest.raises(type(erro)) as capturado:
        fetch_fn(request_fn, *extra_args)
    assert capturado.value is erro
    request_fn.assert_called_once()


@pytest.mark.parametrize(("fetch_fn", "extra_args"), _FETCHES)
def test_404_fora_da_listagem_propaga(fetch_fn, extra_args):
    """Só a listagem lê o 404 do CNJ inexistente como ausência."""
    request_fn = MagicMock(side_effect=_processo_inexistente())
    with pytest.raises(requests.HTTPError):
        fetch_fn(request_fn, *extra_args)


# ---------------------------------------------------------------------------
# fetch_process_list
# ---------------------------------------------------------------------------


def test_fetch_process_list_404_do_cnj_inexistente_e_lista_vazia():
    request_fn = MagicMock(side_effect=_processo_inexistente())
    assert fetch_process_list(request_fn, CNJ, BASE_API_URL_V2) == {"content": []}


@pytest.mark.parametrize(
    "payload",
    [[{"numeroProcesso": CNJ}], {"content": {"numeroProcesso": CNJ}}, {"outra": []}, "texto", {"content": ["x"]}],
    ids=["lista", "content-objeto", "sem-content", "escalar", "item-escalar"],
)
def test_fetch_process_list_forma_errada_levanta_json_invalido(payload):
    request_fn = MagicMock(return_value=_json_response(payload))
    with pytest.raises(InvalidJSONResponseError) as info:
        fetch_process_list(request_fn, CNJ, BASE_API_URL_V2)
    assert info.value.forma_errada


def test_fetch_process_list_happy_path_returns_json():
    request_fn = MagicMock(return_value=_json_response({"content": [{"numeroProcesso": CNJ}]}))

    result = fetch_process_list(request_fn, CNJ, BASE_API_URL_V2)

    assert result == {"content": [{"numeroProcesso": CNJ}]}
    method, url = request_fn.call_args.args
    assert method == "GET"
    assert url.endswith(f"?numeroProcesso={CNJ}")


# ---------------------------------------------------------------------------
# fetch_process_details
# ---------------------------------------------------------------------------


def test_fetch_process_details_happy_path_returns_json():
    request_fn = MagicMock(return_value=_json_response({"numeroProcesso": CNJ, "detalhes": {}}))

    result = fetch_process_details(request_fn, CNJ, BASE_API_URL_V2)

    assert result == {"numeroProcesso": CNJ, "detalhes": {}}


def test_fetch_process_details_aceita_lista_com_objeto():
    """Forma dos samples capturados: lista com o objeto de detalhes."""
    request_fn = MagicMock(return_value=_json_response([{"numeroProcesso": CNJ}]))
    assert fetch_process_details(request_fn, CNJ, BASE_API_URL_V2) == [{"numeroProcesso": CNJ}]


def test_fetch_process_details_sem_json_cita_o_endereco_pedido():
    """Depois de um redirecionamento, ``response.url`` é outro; o erro cita o endereço pedido."""
    response = resposta_falsa(
        "<html>manutenção</html>",
        headers={"Content-Type": "text/html"},
        url="https://portaldeservicos.pdpj.jus.br/manutencao",
        encoding="utf-8",
    )
    request_fn = MagicMock(return_value=response)

    with pytest.raises(InvalidJSONResponseError) as capturado:
        fetch_process_details(request_fn, CNJ, BASE_API_URL_V2)

    assert capturado.value.url == f"{BASE_API_URL_V2}{CNJ}"
    assert not capturado.value.forma_errada


@pytest.mark.parametrize("payload", [[], ["texto"], "texto", 3], ids=["vazia", "lista-escalar", "str", "int"])
def test_fetch_process_details_forma_errada_levanta_json_invalido(payload):
    request_fn = MagicMock(return_value=_json_response(payload))
    with pytest.raises(InvalidJSONResponseError) as info:
        fetch_process_details(request_fn, CNJ, BASE_API_URL_V2)
    assert info.value.forma_errada


# ---------------------------------------------------------------------------
# fetch_document_text
# ---------------------------------------------------------------------------


def test_fetch_document_text_happy_path_decodes_utf8():
    request_fn = MagicMock(return_value=resposta_falsa("conteúdo do documento"))

    result = fetch_document_text(request_fn, "1234567-89.0123.4.56.7890", DOC_ID, BASE_API_URL_V1_DOCS)

    assert result == "conteúdo do documento"
    # CNJ limpo no caminho e o original, com máscara, na query string.
    assert request_fn.call_args.args == (
        "GET",
        (f"{BASE_API_URL_V1_DOCS}{CNJ}/documentos/{DOC_ID}/texto"
        f"?numeroProcesso=1234567-89.0123.4.56.7890&idDocumento={DOC_ID}"),
    )
    # Sem ``authorization``: quem o põe é o ``AuthPdpj`` em ``session.auth``.
    assert request_fn.call_args.kwargs["headers"] == {
        "accept": "*/*",
        "user-agent": USER_AGENT,
        "referer": "https://portaldeservicos.pdpj.jus.br/consulta",
    }


def test_fetch_document_text_falls_back_to_response_text_on_unicode_error():
    """O texto sai pelo ``encoding`` da resposta quando o corpo não é UTF-8.

    As aspas do cp1252 (``0x93`` e ``0x94``) não são UTF-8 e, em latin-1, seriam controles.
    """
    corpo = "“conteúdo”".encode("cp1252")
    request_fn = MagicMock(return_value=resposta_falsa(corpo, encoding="cp1252"))

    result = fetch_document_text(request_fn, CNJ, DOC_ID, BASE_API_URL_V1_DOCS)

    assert result == "“conteúdo”"


# ---------------------------------------------------------------------------
# fetch_document_binary
# ---------------------------------------------------------------------------


def test_fetch_document_binary_happy_path_returns_bytes():
    request_fn = MagicMock(return_value=resposta_falsa(b"PDF-binary-payload"))

    result = fetch_document_binary(request_fn, CNJ, DOC_ID, BASE_API_URL_V2)

    assert result == b"PDF-binary-payload"


@pytest.mark.parametrize(
    ("fetch_fn", "extra_args", "perfil"),
    [
        (fetch_process_list, (CNJ, BASE_API_URL_V2), "listagem"),
        (fetch_process_details, (CNJ, BASE_API_URL_V2), "listagem"),
        (fetch_document_text, (CNJ, DOC_ID, BASE_API_URL_V1_DOCS), "documento"),
        (fetch_document_binary, (CNJ, DOC_ID, BASE_API_URL_V2), "documento"),
    ],
)
def test_fetch_usa_perfil_sem_timeout_literal(fetch_fn, extra_args, perfil):
    """``timeout=`` na chamada venceria o perfil e anularia ``politica=``."""
    request_fn = MagicMock(return_value=_json_response({"content": []}))

    fetch_fn(request_fn, *extra_args)

    method, url = request_fn.call_args.args
    assert method == "GET"
    assert url.startswith("http")
    assert request_fn.call_args.kwargs["perfil"] == perfil
    assert "timeout" not in request_fn.call_args.kwargs
