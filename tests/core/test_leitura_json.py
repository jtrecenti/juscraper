"""Leitura do corpo JSON: ``exigir_json``, ``corpo_json`` e a regra que impede ``.json()`` cru em ``src/``.

O ``.json()`` cru solta ``requests.JSONDecodeError`` sem URL nem corpo quando
um 200 traz HTML (manutenção, proxy, WAF). A leitura passa pelos helpers de
:mod:`juscraper.core.parse_utils`: ``exigir_json`` levanta
``InvalidJSONResponseError`` com o contexto, e ``corpo_json`` devolve ``None``
para a conferência da página (``exigir_pagina``) levantar com página e URL.
O ``.json()`` cru solta ``requests.JSONDecodeError`` sem URL nem corpo quando um 200 traz HTML.
"""
from __future__ import annotations

import ast
import functools

import pytest
import requests
import responses

from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.core.failures import motivo_falha
from juscraper.core.parse_utils import corpo_json, corpo_json_objeto, exigir_json
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo, nos_da_arvore

URL = "https://portal.test/api/busca"
HTML = "<html><body>Sistema em manutencao</body></html>"

PERMITIDOS: dict[tuple[str, str], str] = {
    ("core/parse_utils.py", "corpo_json"): "o helper que devolve None para o corpo que não é JSON",
    ("core/parse_utils.py", "exigir_json"): "o helper que levanta InvalidJSONResponseError com URL, status e corpo",
    ("core/http.py", "HTTPScraper._response_is_json"): "confere o corpo para o expect_json do _request_with_retry",
    ("aggregators/_pdpj_sso/login.py", "_corpo_json"): (
        "``Response`` do Playwright, não do ``requests``: os erros de leitura vêm por parâmetro"
    ),
}
"""Únicos lugares de ``src/juscraper`` que chamam ``.json()``: (arquivo, escopo qualificado) -> motivo."""


def _resposta(corpo: str, *, content_type: str = "text/html", status: int = 200) -> requests.Response:
    with responses.RequestsMock() as mock:
        mock.add(responses.GET, URL, body=corpo, status=status, content_type=content_type)
        return requests.get(URL, timeout=1)


def _e_leitura_de_corpo(node: ast.Call) -> bool:
    """``x.json(...)``, ou ``json.loads`` sobre ``.text``/``.content`` (``json.loads(r.text.strip())``)."""
    if not isinstance(node.func, ast.Attribute):
        return False
    func = node.func
    if func.attr == "json":
        return True
    if func.attr != "loads" or not isinstance(func.value, ast.Name) or func.value.id != "json":
        return False
    return any(
        isinstance(parte, ast.Attribute) and parte.attr in {"text", "content"}
        for argumento in node.args
        for parte in ast.walk(argumento)
    )


def _leituras(arvore: ast.AST) -> list[tuple[str, int]]:
    """``(escopo qualificado, linha)`` de cada leitura de corpo em ``arvore``."""
    return [
        (escopo, no.lineno)
        for escopo, no, _ in nos_com_escopo(arvore)
        if isinstance(no, ast.Call) and _e_leitura_de_corpo(no)
    ]


@functools.cache
def _leituras_de_corpo() -> tuple[tuple[str, str, int], ...]:
    return tuple(
        (caminho, escopo, linha)
        for caminho, arvore in arvores_do_pacote().items()
        for escopo, linha in _leituras(arvore)
    )


def test_json_cru_so_nos_helpers():
    """``.json()`` fora dos helpers volta ao ``JSONDecodeError`` sem contexto: use ``exigir_json`` ou ``corpo_json``."""
    fora = [
        f"{arquivo}:{linha} ({funcao})"
        for arquivo, funcao, linha in _leituras_de_corpo()
        if (arquivo, funcao) not in PERMITIDOS
    ]
    assert not fora, (
        "Leitura de corpo JSON fora dos helpers de juscraper.core.parse_utils; use exigir_json "
        "(levanta InvalidJSONResponseError) ou corpo_json (None para exigir_pagina): " + ", ".join(fora)
    )


@pytest.mark.parametrize(
    ("codigo", "leitura"),
    [
        ("r.json()", True),
        ("json.loads(r.text)", True),
        ("json.loads(r.text.strip())", True),
        ("json.loads(r.content.decode())", True),
        ("json.loads(caminho.read_text())", False),
        ("r.text", False),
    ],
)
def test_reconhece_as_leituras_de_corpo(codigo, leitura):
    assert bool(_leituras(ast.parse(codigo))) is leitura


def test_permitidos_ainda_existem():
    """Item da lista que não lê mais corpo sai dela, para a lista não liberar uma leitura nova no lugar."""
    encontrados = {(arquivo, funcao) for arquivo, funcao, _ in _leituras_de_corpo()}
    assert encontrados >= set(PERMITIDOS), set(PERMITIDOS) - encontrados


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


def test_da_resposta_so_no_nucleo():
    """Fora de ``core/``, o corpo se lê com ``exigir_json``, que cuida do que não é JSON.

    O erro que o raspador levanta vem depois da leitura, sobre o JSON válido na
    forma que o endpoint não usa: ``InvalidJSONResponseError.fora_da_forma``.
    Com ``da_resposta``, a mensagem diria que o corpo não é JSON.
    """
    fora = [
        f"{caminho}:{no.lineno}"
        for caminho, arvore in arvores_do_pacote().items()
        if not caminho.startswith("core/")
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Call) and nome_chamado(no) == "da_resposta"
    ]
    assert not fora, (
        "InvalidJSONResponseError.da_resposta fora do núcleo; o corpo que não é JSON se lê com exigir_json, "
        "e o JSON fora da forma levanta InvalidJSONResponseError.fora_da_forma: " + ", ".join(fora)
    )


def test_fora_da_forma_traz_o_contexto_e_a_mensagem_de_forma():
    erro = InvalidJSONResponseError.fora_da_forma(_resposta('{"x": 1}', content_type="application/json"), url="u")

    assert erro.forma_errada
    assert (erro.url, erro.status_code, erro.attempts, erro.snippet) == ("u", 200, 1, '{"x": 1}')
    assert str(erro).startswith("Resposta JSON fora da forma esperada em u ")
