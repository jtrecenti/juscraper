"""Sessão do Projudi já autorizada pelo Cloudflare Turnstile, informada por quem usa o raspador.

Desde 12/11/2026 (Projudi 3.194.1) a busca de jurisprudência do TJGO só traz
resultados numa sessão que passou pelo Turnstile: o primeiro POST com o token
autoriza a sessão, e as buscas seguintes nela dispensam o token. O widget não
se resolve num navegador controlado pelo Playwright (testado em 10/12/2026, de
IP residencial: Chromium e Chrome, com e sem janela, também com o clique de uma
pessoa, que a Cloudflare recusou). Por isso a autorização vem de fora: a pessoa
faz uma busca no navegador e passa o cookie ``JSESSIONID`` ao raspador.

O balanceador do Projudi escolhe o servidor pelo cookie ``WIDPROP``; sem ele, a
requisição cai noutro servidor, que abre outra sessão. O ``WIDPROP`` sai do
sufixo ``:server-<id>`` do ``JSESSIONID`` (``<id>.cp09:server-cp09-1`` vem com
``WIDPROP=.cp09-1``).
"""
from __future__ import annotations

import os
import re

import requests

from juscraper.core.exceptions import FalhaDeAutenticacaoError

VARIAVEL_DE_AMBIENTE = "TJGO_JSESSIONID"
COOKIE_DOMAIN = "projudi.tjgo.jus.br"
_SERVIDOR_RE = re.compile(r"^[^:\s]+:server-([\w-]+)$")

COMO_AUTORIZAR = (
    "Para autorizar: abra https://projudi.tjgo.jus.br/ConsultaJurisprudencia no navegador, "
    "resolva a verificação \"Confirme que é humano\", faça uma busca que traga resultados e copie "
    "o valor inteiro do cookie JSESSIONID de projudi.tjgo.jus.br (ferramentas do desenvolvedor > "
    "Aplicativo/Armazenamento > Cookies). Depois passe jus.scraper(\"tjgo\", jsessionid=\"...\") "
    f"ou defina a variável de ambiente {VARIAVEL_DE_AMBIENTE}."
)


class SessaoTJGOExpiradaError(FalhaDeAutenticacaoError, RuntimeError):
    """A sessão informada em ``jsessionid`` venceu, e o Projudi abriu outra, sem a autorização do Turnstile.

    Herda de :class:`~juscraper.core.exceptions.FalhaDeAutenticacaoError`:
    propaga em todo laço, porque nenhuma página seguinte viria com resultados
    sem uma sessão autorizada de novo.
    """


def ler_jsessionid(jsessionid: str | None) -> str | None:
    """Devolve o ``JSESSIONID`` informado ou o da variável de ambiente, sem aspas nem espaços; ``None`` sem nenhum.

    Raises:
        ValueError: O valor não termina em ``:server-<id>``, de onde sai o
            ``WIDPROP`` (por exemplo, só a parte antes do ponto foi copiada).
    """
    if jsessionid is None:
        jsessionid = os.environ.get(VARIAVEL_DE_AMBIENTE)
    valor = (jsessionid or "").strip().strip("\"'")
    if not valor:
        return None
    if _SERVIDOR_RE.match(valor) is None:
        raise ValueError(
            "TJGO: o JSESSIONID informado não termina em ':server-<id>', como "
            "'AbC123.cp09:server-cp09-1'. Copie o valor inteiro do cookie."
        )
    return valor


def autorizar_sessao(session: requests.Session, jsessionid: str) -> None:
    """Põe em ``session`` os cookies ``JSESSIONID`` e ``WIDPROP`` da sessão lida por :func:`ler_jsessionid`."""
    servidor = jsessionid.rsplit(":server-", 1)[1]
    session.cookies.set("JSESSIONID", jsessionid, domain=COOKIE_DOMAIN, path="/")
    session.cookies.set("WIDPROP", f".{servidor}", domain=COOKIE_DOMAIN, path="/")


def conferir_sessao(resp: requests.Response) -> None:
    """Levanta :class:`SessaoTJGOExpiradaError` se ``resp`` abriu outra sessão (``Set-Cookie`` de ``JSESSIONID``).

    Na sessão válida o Projudi não manda o cookie de novo; na vencida ou
    desconhecida, manda um ``JSESSIONID`` novo (observado em 10/12/2026).
    """
    if "JSESSIONID" in resp.cookies:
        raise SessaoTJGOExpiradaError(
            "TJGO: a sessão informada em jsessionid venceu, e o portal abriu outra, que não passou "
            "pelo Cloudflare Turnstile. " + COMO_AUTORIZAR
        )
