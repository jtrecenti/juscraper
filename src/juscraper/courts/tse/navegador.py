"""Tokens do hCaptcha da busca do TSE, gerados no Chrome da máquina.

A busca exige um token do hCaptcha invisível do portal, de uso único. Num
Chrome aberto como processo comum, com o Playwright ligado a ele só por CDP,
o hCaptcha entrega o token sem desafio, em menos de 1 s; num navegador
lançado pelo Playwright, ele pede um desafio (22/12/2026). O gerador é o
comum, de :mod:`juscraper.core.token_no_navegador`; aqui fica só a página do TSE.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from juscraper.core import token_no_navegador
from juscraper.core.token_no_navegador import CaptchaNaPagina, TokenDoCaptchaError

from .download import PORTAL

__all__ = ["PAGINA_DA_BUSCA", "USO", "TokenDoCaptchaError", "gerador_de_token"]

USO = "a busca de jurisprudência do TSE"
PAGINA_DA_BUSCA = f"{PORTAL}/#/jurisprudencia/pesquisa"

HCAPTCHA_DO_TSE = CaptchaNaPagina(
    fonte="TSE",
    captcha="hCaptcha",
    uso=USO,
    parametro='jus.scraper("tse", navegador=...)',
    url=PAGINA_DA_BUSCA,
    pronto="() => window.hcaptcha && document.querySelector('iframe[data-hcaptcha-widget-id]')",
    executar="""async (ms) => {
        const prazo = new Promise((_, falhar) => setTimeout(() => falhar(new Error("prazo esgotado")), ms));
        return (await Promise.race([window.hcaptcha.execute({async: true}), prazo])).response;
    }""",
    # O Akamai do portal bloqueia o IP com uma página "Access Denied", sem o widget.
    bloqueio=("Akamai", "Access Denied"),
    # O portal levou de 2 s a 12 s para montar o widget do hCaptcha em 22/12/2026.
    espera_pela_pagina=60.0,
    # Sem desafio, o token sai em menos de 3 s.
    espera_pelo_token=60.0,
)


@contextmanager
def gerador_de_token(*, navegador: str | None = None) -> Iterator[Callable[[], str]]:
    """Dá a função que devolve um token novo do hCaptcha do TSE a cada chamada.

    É o :func:`juscraper.core.token_no_navegador.gerador_de_token` na página
    de busca do TSE: o Chrome abre no primeiro token e fecha na saída.

    Args:
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.

    Raises:
        ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
        RuntimeError: Sem navegador instalado, ou o navegador não abriu.
        BotChallengeBlockedError: O Akamai do portal bloqueou o IP.
        TokenDoCaptchaError: O hCaptcha não entregou o token no prazo.
    """
    with token_no_navegador.gerador_de_token(HCAPTCHA_DO_TSE, navegador=navegador) as gerar:
        yield gerar
