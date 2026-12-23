"""Leitura do corpo JSON da resposta HTTP.

São os únicos leitores aceitos em ``src/`` para o corpo JSON
(:func:`corpo_json`, :func:`exigir_json`; ver ``tests/core/test_leitura_json.py``).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, TypeVar, overload

from .exceptions import InvalidJSONResponseError

if TYPE_CHECKING:
    import requests

_Forma = TypeVar("_Forma")


class RespostaComJson(Protocol):
    """Resposta HTTP capaz de decodificar o corpo JSON."""

    def json(self) -> object:
        """Decodifica o corpo JSON da resposta."""


def corpo_json(resposta: RespostaComJson) -> object:
    """O corpo JSON decodificado da ``resposta``; ``None`` quando ele não é JSON.

    Para passar a :func:`~juscraper.utils.pagination.exigir_pagina`, que recusa
    o ``None`` com tribunal, página e URL.
    """
    try:
        return resposta.json()
    except ValueError:  # ``json.JSONDecodeError`` herda de ``ValueError``
        return None


def corpo_json_objeto(resposta: requests.Response) -> dict[str, Any]:
    """O corpo JSON da ``resposta`` quando ele é um objeto; ``{}`` no resto, para ler um campo com ``.get``."""
    corpo = corpo_json(resposta)
    return corpo if isinstance(corpo, dict) else {}


@overload
def exigir_json(resposta: requests.Response, *, url: str | None = None) -> object: ...


@overload
def exigir_json(resposta: requests.Response, forma: type[_Forma], *, url: str | None = None) -> _Forma: ...


def exigir_json(resposta: requests.Response, forma: type = object, *, url: str | None = None) -> object:
    """O corpo JSON decodificado da ``resposta``; o que não é JSON levanta com contexto.

    Para o corpo que precisa ser JSON e não ganha nova tentativa.

    Args:
        resposta: A resposta a ler.
        forma: Tipo exigido do topo do JSON (``dict``, ``list``); o de outro
            tipo levanta com ``forma_errada=True``. Sem ele, qualquer JSON passa.
        url: Endereço que vai no erro. ``None`` usa ``resposta.url``.

    Raises:
        InvalidJSONResponseError: Com URL, status e começo do corpo, quando o corpo não é JSON ou não é ``forma``.
    """
    try:
        dados = resposta.json()
    except ValueError as exc:  # ``json.JSONDecodeError`` herda de ``ValueError``
        raise InvalidJSONResponseError.da_resposta(resposta, url=url) from exc
    if not isinstance(dados, forma):
        raise InvalidJSONResponseError.fora_da_forma(resposta, url=url)
    return dados
