"""Gates da leitura do corpo JSON: ``.json()`` cru só nos helpers, e ``da_resposta`` só no núcleo.

O ``.json()`` cru solta ``requests.JSONDecodeError`` sem URL nem corpo quando
um 200 traz HTML. Os helpers de :mod:`juscraper.core.corpo_json` e o
comportamento deles ficam em ``tests/core/test_leitura_json.py``.
"""
from __future__ import annotations

import ast
import functools

import pytest

from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo, nos_da_arvore

PERMITIDOS: dict[tuple[str, str], str] = {
    ("core/corpo_json.py", "corpo_json"): "o helper que devolve None para o corpo que não é JSON",
    ("core/corpo_json.py", "exigir_json"): "o helper que levanta InvalidJSONResponseError com URL, status e corpo",
    ("core/http.py", "HTTPScraper._response_is_json"): "confere o corpo para o expect_json do _request_with_retry",
    ("aggregators/_pdpj_sso/login.py", "_corpo_json"): (
        "``Response`` do Playwright, não do ``requests``: os erros de leitura vêm por parâmetro"
    ),
}
"""Únicos lugares de ``src/juscraper`` que chamam ``.json()``: (arquivo, escopo qualificado) -> motivo."""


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
        "Leitura de corpo JSON fora dos helpers de juscraper.core.corpo_json; use exigir_json "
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
