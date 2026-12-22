"""O portal falso do ``cpopg`` do TJMS: a fábrica de tokens, o ``uuidCaptcha``, a busca e os documentos.

Usado por ``test_cpopg_contract.py`` e pelo cenário de pasta completa de
``tests/test_retomada_pasta_completa.py``.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

from juscraper.courts._esaj.pasta import parse_parametros_pasta
from juscraper.courts.tjms import client
from juscraper.courts.tjms.client import TJMSScraper, _RitmoDaBusca
from tests._helpers import PDF_FALSO, load_sample, load_sample_bytes
from tests.fixtures.capture._esaj_cpopg import parametros_da_busca

BASE = TJMSScraper.BASE_URL
_HTML = "text/html;charset=UTF-8"
UUID = "sajcaptcha_0123456789abcdef"
ROTA_DOCUMENTO = "abrirDocumentoVinculadoMovimentacao.do"


class _FabricaFalsa:
    """O Chrome do reCAPTCHA: ``token-1``, ``token-2``... e quantas vezes abriu e fechou.

    ``ritmo`` é o intervalo entre as buscas que :func:`instalar_fabrica_falsa`
    pôs no raspador, para o teste ler se a última busca foi recusada.
    """

    abertas = 0
    fechadas = 0
    tokens = 0
    ritmo: _RitmoDaBusca

    def __init__(self, url_da_pagina: str, *, tribunal: str, uso: str) -> None:
        assert url_da_pagina == f"{BASE}cpopg5/open.do"
        assert (tribunal, uso) == ("TJMS", "o cpopg")

    def __enter__(self) -> _FabricaFalsa:
        type(self).abertas += 1
        return self

    def __exit__(self, *_erro: object) -> None:
        type(self).fechadas += 1

    def token(self) -> str:
        type(self).tokens += 1
        return f"token-{type(self).tokens}"


def instalar_fabrica_falsa(monkeypatch: Any) -> type[_FabricaFalsa]:
    """Troca o Chrome do reCAPTCHA pela fábrica falsa, zerada, e zera o ritmo das buscas de outro teste.

    ``monkeypatch`` é o do pytest ou o ``mocker`` (``mocker.patch.object`` faz o mesmo papel).
    """
    ritmo = _RitmoDaBusca()
    falsa = type("_Fabrica", (_FabricaFalsa,), {"abertas": 0, "fechadas": 0, "tokens": 0, "ritmo": ritmo})
    trocar = monkeypatch.setattr if hasattr(monkeypatch, "setattr") else monkeypatch.patch.object
    trocar(client, "FabricaDeTokens", falsa)
    trocar(TJMSScraper, "_ritmo_da_busca", ritmo)
    return falsa


def registrar_uuid() -> None:
    """``captchaControleAcesso.do`` dá o ``uuidCaptcha`` a cada busca."""
    responses.add(
        responses.POST,
        f"{BASE}cpopg5/captchaControleAcesso.do",
        json={"uuidCaptcha": UUID},
        match=[urlencoded_params_matcher({"uuidCaptcha": "", "conversationId": ""}, allow_blank=True)],
    )


def registrar_busca(cnj: str, token: str, sample: str = "cpopg/search.html") -> None:
    """``cpopg5/search.do`` de ``cnj`` com ``token`` e o ``uuidCaptcha``, respondendo com ``sample``."""
    parametros = parametros_da_busca(cnj) | {"recaptcha_response_token": token, "uuidCaptcha": UUID}
    responses.add(
        responses.GET,
        f"{BASE}cpopg5/search.do",
        body=load_sample_bytes("tjms", sample),
        content_type=_HTML,
        match=[query_param_matcher(parametros)],
    )


def registrar_documento(cd_documento: str) -> None:
    """302 do eSAJ para a pasta gravada, a pasta e o ``getPDF.do`` dela."""
    destino = json.loads(load_sample("tjms", "documentos/redirecionamentos.json"))[f"movimentacao_{cd_documento}"]
    responses.add(
        responses.GET,
        f"{BASE}cpopg5/{ROTA_DOCUMENTO}",
        status=302,
        headers={"Location": destino},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    pasta = load_sample_bytes("tjms", f"documentos/pasta_{cd_documento}.html")
    responses.add(
        responses.GET,
        destino.split("?")[0],
        body=pasta,
        content_type=_HTML,
        match=[query_param_matcher(dict(parse_qsl(urlsplit(destino).query, keep_blank_values=True)))],
    )
    parametros = parse_parametros_pasta(pasta.decode("utf-8"))
    assert parametros is not None
    responses.add(
        responses.GET,
        f"{BASE}pastadigital/getPDF.do",
        body=PDF_FALSO,
        content_type="application/pdf",
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )
