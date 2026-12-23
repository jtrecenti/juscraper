"""O que outros testes usam de ``test_cpopg_familia_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock

import responses
from responses.matchers import body_matcher, query_param_matcher

from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts._esaj import recaptcha
from juscraper.courts._esaj.cpopg import EsajCpopgScraper
from tests._helpers import classe_da_sigla, load_sample_bytes
from tests.fixtures.capture import tjac, tjal, tjam, tjce, tjms
from tests.fixtures.capture._esaj_cpopg import TOKEN_FICTICIO, UUID_FICTICIO, parametros_da_busca

CNJS = {modulo.__name__.rsplit(".", 1)[1]: modulo.CPOPG_CNJ for modulo in (tjac, tjal, tjam, tjce, tjms)}

_HTML = "text/html;charset=UTF-8"


def _classe(sigla: str) -> type[EsajCpopgScraper]:
    classe: type[EsajCpopgScraper] = classe_da_sigla(sigla)
    return classe


def base_url(sigla: str) -> str:
    return _classe(sigla).BASE_URL


def url_cpopg(sigla: str) -> str:
    """``BASE_URL`` mais a rota do ``cpopg`` (``cpopg5/`` no TJMS)."""
    return f"{base_url(sigla)}{_classe(sigla).CPOPG_PATH}"


def tem_recaptcha(sigla: str) -> bool:
    return _classe(sigla).CPOPG_RECAPTCHA


def rotas_da_busca(sigla: str) -> list[str]:
    """As rotas que a busca de um CNJ pede: no TJMS, o ``uuidCaptcha`` da sessão antes do ``search.do``."""
    return (["captchaControleAcesso.do"] if tem_recaptcha(sigla) else []) + ["search.do"]


def trocar_o_recaptcha(mocker: Any, tokens: Callable[[], str] = lambda: TOKEN_FICTICIO) -> MagicMock:
    """Troca o Chrome do reCAPTCHA por ``tokens``, que devolve um token a cada busca; devolve o gerador falso.

    O intervalo entre os tokens, que é da classe, recomeça: sem isto, o teste
    esperaria pelo token do anterior.
    """

    @contextmanager
    def gerador_falso(
        _captcha: object,
        *,
        navegador: str | None = None,  # noqa: ARG001 - aceita a chamada do gerador verdadeiro
    ) -> Iterator[Callable[[], str]]:
        yield tokens

    mocker.patch.object(recaptcha.RecaptchaDoCpopg, "_intervalo_entre_tokens", IntervaloEntrePedidos())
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
