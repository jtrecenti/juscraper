"""O que outros testes usam de ``test_cpopg_familia_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import parse_qsl, urlsplit

import responses
from responses.matchers import body_matcher, query_param_matcher

from juscraper.courts._esaj import recaptcha
from juscraper.courts._esaj.cpopg import EsajCpopgScraper
from juscraper.courts._esaj.pasta import documentos_vinculados, parse_parametros_pasta
from tests._helpers import PDF_FALSO, classe_da_sigla, load_sample, load_sample_bytes
from tests.fixtures.capture import tjac, tjal, tjam, tjce, tjms
from tests.fixtures.capture._esaj_cpopg import TOKEN_FICTICIO, UUID_FICTICIO, parametros_da_busca

CNJS = {modulo.__name__.rsplit(".", 1)[1]: modulo.CPOPG_CNJ for modulo in (tjac, tjal, tjam, tjce, tjms)}

_HTML = "text/html;charset=UTF-8"

ROTA_DOCUMENTO = "abrirDocumentoVinculadoMovimentacao.do"


def _classe(sigla: str) -> type[EsajCpopgScraper]:
    classe: type[EsajCpopgScraper] = classe_da_sigla(sigla)
    return classe


def base_url(sigla: str) -> str:
    return _classe(sigla).BASE_URL


def url_cpopg(sigla: str) -> str:
    """``BASE_URL`` mais a rota do ``cpopg`` (``cpopg5/`` no TJMS)."""
    return f"{base_url(sigla)}{_classe(sigla).CPOPG_PATH}"


def tem_recaptcha(sigla: str) -> bool:
    """Se o raspador troca o CAPTCHA do ``cpopg``, que na família não há (o reCAPTCHA do TJMS)."""
    return _classe(sigla)._captcha_do_cpopg is not EsajCpopgScraper._captcha_do_cpopg  # noqa: SLF001 - o gancho é interno


def rotas_da_busca(sigla: str) -> list[str]:
    """As rotas que a busca de um CNJ pede: no TJMS, o ``uuidCaptcha`` da sessão antes do ``search.do``."""
    return (["captchaControleAcesso.do"] if tem_recaptcha(sigla) else []) + ["search.do"]


def trocar_o_recaptcha(mocker: Any, tokens: Callable[[], str] = lambda: TOKEN_FICTICIO) -> MagicMock:
    """Troca o Chrome do reCAPTCHA por ``tokens``, que devolve um token a cada busca; devolve o gerador falso."""

    @contextmanager
    def gerador_falso(
        _captcha: object,
        *,
        navegador: str | None = None,  # noqa: ARG001 - aceita a chamada do gerador verdadeiro
    ) -> Iterator[Callable[[], str]]:
        yield tokens

    gerador: MagicMock = mocker.patch.object(recaptcha, "gerador_de_token", side_effect=gerador_falso)
    return gerador


def registrar_uuid(sigla: str, uuid: str = UUID_FICTICIO) -> None:
    """``captchaControleAcesso.do`` dando ``uuid`` à sessão, como o eSAJ do TJMS."""
    responses.add(
        responses.POST,
        f"{url_cpopg(sigla)}captchaControleAcesso.do",
        json={"uuidCaptcha": uuid},
        match=[body_matcher("uuidCaptcha=")],
    )


def registrar_busca(sigla: str, cnj: str, sample: str = "cpopg/search.html", token: str = TOKEN_FICTICIO) -> None:
    """``search.do`` de ``cnj`` respondendo com ``sample``, com os parâmetros que o raspador manda.

    No tribunal com reCAPTCHA, registra também o ``uuidCaptcha`` da sessão, e a
    busca só casa com ``token`` e o :data:`UUID_FICTICIO`.
    """
    parametros = parametros_da_busca(cnj)
    if tem_recaptcha(sigla):
        registrar_uuid(sigla)
        parametros |= {"recaptcha_response_token": token, "uuidCaptcha": UUID_FICTICIO}
    responses.add(
        responses.GET,
        f"{url_cpopg(sigla)}search.do",
        body=load_sample_bytes(sigla, sample),
        content_type=_HTML,
        match=[query_param_matcher(parametros)],
    )


def publicos(sigla: str) -> list[str]:
    """Os ``cdDocumento`` públicos da página do processo, na ordem dela."""
    return [doc.cd_documento for doc in documentos_vinculados(load_sample(sigla, "cpopg/search.html")) if doc.publico]


def registrar_documento(sigla: str, cd_documento: str) -> None:
    """302 do eSAJ para a pasta gravada, a pasta e o ``getPDF.do`` dela."""
    redirecionamentos = json.loads(load_sample(sigla, "documentos/redirecionamentos.json"))
    destino = redirecionamentos[f"movimentacao_{cd_documento}"]
    responses.add(
        responses.GET,
        f"{url_cpopg(sigla)}{ROTA_DOCUMENTO}",
        status=302,
        headers={"Location": destino},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    pasta = load_sample_bytes(sigla, f"documentos/pasta_{cd_documento}.html")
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
        f"{base_url(sigla)}pastadigital/getPDF.do",
        body=PDF_FALSO,
        content_type="application/pdf",
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )
