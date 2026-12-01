"""Leitura do corpo JSON: ``exigir_json``, ``corpo_json`` e a regra que impede ``.json()`` cru em ``src/``.

O ``.json()`` cru solta ``requests.JSONDecodeError`` sem URL nem corpo quando
um 200 traz HTML (manutenção, proxy, WAF). A leitura passa pelos helpers de
:mod:`juscraper.core.parse_utils`: ``exigir_json`` levanta
``InvalidJSONResponseError`` com o contexto, e ``corpo_json`` devolve ``None``
para a conferência da página (``exigir_pagina``) levantar com página e URL.
Regra em ``CONTRIBUTING.md`` > **Falhas HTTP, falhas por linha e coleta
parcial** > **Corpo JSON**.
"""
from __future__ import annotations

import ast
import functools

import pytest
import requests
import responses

from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.core.failures import motivo_falha
from juscraper.core.parse_utils import corpo_json, exigir_json
from tests._ast_do_pacote import arquivos_do_pacote, arvores_do_pacote, nome_chamado, nos_com_escopo

URL = "https://portal.test/api/busca"
HTML = "<html><body>Sistema em manutencao</body></html>"

# Únicos lugares de ``src/juscraper`` que chamam ``.json()``: (arquivo, escopo qualificado).
PERMITIDOS = {
    ("core/parse_utils.py", "corpo_json"),
    ("core/parse_utils.py", "exigir_json"),
    # Confere o corpo para o ``expect_json`` do ``_request_with_retry``.
    ("core/http.py", "HTTPScraper._response_is_json"),
    # ``Response`` do Playwright, não do ``requests``: os erros de leitura vêm por parâmetro.
    ("aggregators/_pdpj_sso/login.py", "_corpo_json"),
}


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
        for arquivo, caminho in arquivos_do_pacote()
        for escopo, linha in _leituras(ast.parse(arquivo.read_text(encoding="utf-8")))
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
    assert encontrados >= PERMITIDOS, PERMITIDOS - encontrados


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


def test_da_resposta_corta_o_corpo_em_200_caracteres():
    erro = InvalidJSONResponseError.da_resposta(_resposta("x" * 500), attempts=3)
    assert erro.snippet == "x" * 200
    assert erro.attempts == 3
    assert erro.url == URL


def test_herda_de_value_error_como_o_json_decode_error():
    """Quem capturava o ``requests.JSONDecodeError`` com ``except ValueError`` continua capturando."""
    with pytest.raises(ValueError, match="Sistema em manutencao"):
        exigir_json(_resposta(HTML))


def _da_resposta_sem_forma_errada(arvore: ast.AST) -> list[int]:
    """Linhas das chamadas a ``da_resposta`` sem ``forma_errada=True``."""
    return [
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Call)
        and nome_chamado(no) == "da_resposta"
        and not any(
            kw.arg == "forma_errada" and isinstance(kw.value, ast.Constant) and kw.value.value is True
            for kw in no.keywords
        )
    ]


def test_da_resposta_fora_do_nucleo_e_forma_errada():
    """Fora de ``core/``, o corpo é lido por ``exigir_json``, que cuida do que não é JSON.

    ``da_resposta`` num raspador vem depois da leitura, sobre o JSON válido na
    forma que o endpoint não usa: sem ``forma_errada=True``, a mensagem diria
    que o corpo não é JSON.
    """
    fora = [
        f"{caminho}:{linha}"
        for caminho, arvore in arvores_do_pacote().items()
        if not caminho.startswith("core/")
        for linha in _da_resposta_sem_forma_errada(arvore)
    ]
    assert not fora, (
        "InvalidJSONResponseError.da_resposta fora do núcleo sem forma_errada=True; o corpo que não é JSON "
        "se lê com exigir_json: " + ", ".join(fora)
    )


@pytest.mark.parametrize(
    ("codigo", "achado"),
    [
        ("InvalidJSONResponseError.da_resposta(r)", True),
        ("InvalidJSONResponseError.da_resposta(r, url=u, forma_errada=False)", True),
        ("InvalidJSONResponseError.da_resposta(r, forma_errada=x)", True),
        ("InvalidJSONResponseError.da_resposta(r, forma_errada=True)", False),
        ("contagem_da_resposta(r)", False),
    ],
)
def test_reconhece_da_resposta_sem_forma_errada(codigo, achado):
    assert bool(_da_resposta_sem_forma_errada(ast.parse(codigo))) is achado
