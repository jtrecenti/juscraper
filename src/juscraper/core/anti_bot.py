"""Cabeçalhos de navegador e detecção do bloqueio dos bot managers da Akamai e do F5.

Os portais atrás da Akamai seguram sem resposta, ou bloqueiam, requisições que
não parecem de navegador. :data:`BROWSER_HEADERS` é o conjunto de cabeçalhos de
navegador da família ``_trf`` (PJe JSF), de que derivam os da API JSON do PJe
(``_pje_api``) e os do ``cjsg`` do TRF3.

O bloqueio vem como HTTP 403 e vale para a sessão (ou o IP) inteira: retentar
não adianta. :func:`check_bot_challenge` e :func:`guarda_akamai` reconhecem esse
403 no gancho ``on_response`` de
:meth:`~juscraper.core.http.HTTPScraper._request_with_retry` e levantam
:class:`~juscraper.core.exceptions.BotChallengeBlockedError` antes das novas
tentativas. Um 403 com outro corpo segue como erro HTTP comum.

O bot manager do F5 (TSPD) desafia com HTTP 200: :func:`conferir_desafio_f5`
reconhece a página do desafio, também no ``on_response``, e levanta
:class:`~juscraper.core.exceptions.DesafioF5Error`.
"""
from __future__ import annotations

import re

import requests

from .exceptions import BotChallengeBlockedError, DesafioF5Error

# O portal JSF antigo do TRF3 ficava atrás do bot manager da Akamai (cookie
# ``ak_bmsc``), que fechava a conexão das requisições sem estes cabeçalhos; os
# Sec-Fetch-* (e, na época, um ``Accept-Encoding`` com ``br``) fizeram o desafio
# devolver a página em vez de ficar pendurado. O TRF1 e o TRF5 são mais
# tolerantes, mas os mesmos cabeçalhos deixam a abertura da sessão previsível.
# Sem ``Accept-Encoding``: fica o do ``requests``
# (``tests/test_headers_da_sessao.py`` reprova a chave).
BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/147.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}

_AKAMAI_REF_RE = re.compile(
    rb"Reference(?:&#32;|\s)(?:&#35;|#)([0-9a-f]+(?:(?:&#46;|\.)[0-9a-f]+)*)"
)

# Marca do 403 que o Akamai devolveu à API do TRF3 em 15/11/2026, quando o
# sensor de bot não liberou o cliente: a página ``403 Forbidden`` do nginx com
# os scripts do sensor e o contêiner do desafio. Não traz ``Access Denied``,
# então :func:`check_bot_challenge` não a reconhece.
_MARCA_SENSOR_AKAMAI = b'id="sec-overlay"'

# Em 23/12/2026, de IP residencial, a tela e a API do 1º grau do TRF3 deram
# esse 403 ao curl_cffi (extra ``tls``) e a um Chrome comum que executou o
# sensor, e as do 2º grau responderam normalmente ao mesmo IP e ao mesmo
# navegador: a saída não é aguardar nem trocar de IP, como no ``Access Denied``.
_MENSAGEM_SENSOR_AKAMAI = (
    "O bot manager (Akamai) do {tribunal} respondeu em {url} com a página do sensor de bot "
    "(HTTP 403), um desafio em JavaScript que o juscraper não resolve. O bloqueio não vem do "
    "seu IP: aguardar alguns minutos ou trocar de IP não costuma resolver, e o portal recusou "
    "assim também um Chrome comum de IP residencial. Abra o endereço num navegador: se ali "
    "também der 403, o portal está fechado ao acesso público até o tribunal desfazer o bloqueio."
)


def check_bot_challenge(resp: requests.Response, tribunal: str) -> None:
    """Levanta :class:`BotChallengeBlockedError` no 403 ``Access Denied`` da Akamai.

    O bot manager da Akamai responde HTTP 403 com um corpo curto
    ``Access Denied`` e um identificador ``Reference #...``, sem cookie de
    desafio. Só esse formato vira bloqueio, e não todo 403: falhas de
    autorização legítimas seguem como ``HTTPError`` pelo ``raise_for_status``.

    Args:
        resp: Resposta a conferir.
        tribunal: Sigla usada na mensagem do erro.

    Raises:
        BotChallengeBlockedError: A resposta é o 403 ``Access Denied``; a
            referência da Akamai, quando presente, vai em ``reference``.
    """
    if resp.status_code != 403:
        return
    head = resp.content[:600]
    if b"Access Denied" not in head:
        return
    m = _AKAMAI_REF_RE.search(head)
    ref = m.group(1).decode("ascii").replace("&#46;", ".") if m else None
    raise BotChallengeBlockedError(tribunal, resp.url, reference=ref, bot_manager="Akamai")


def guarda_akamai(resp: requests.Response, tribunal: str) -> None:
    """Levanta :class:`BotChallengeBlockedError` no 403 da Akamai, ``Access Denied`` ou sensor de bot.

    Amplia :func:`check_bot_challenge` com a página do sensor de bot, que a
    API JSON do PJe e o ``cjsg`` do TRF3 recebem. Um 403 com outro corpo
    segue para o retry do ``HTTPScraper``. O sensor não é o bloqueio do IP, e
    a mensagem do erro diz isso no lugar da mensagem padrão.

    Args:
        resp: Resposta a conferir.
        tribunal: Sigla usada na mensagem do erro.

    Raises:
        BotChallengeBlockedError: A resposta é um dos dois 403 da Akamai.
    """
    check_bot_challenge(resp, tribunal)
    if resp.status_code == 403 and _MARCA_SENSOR_AKAMAI in resp.content:
        raise BotChallengeBlockedError(
            tribunal,
            resp.url,
            bot_manager="Akamai",
            mensagem=_MENSAGEM_SENSOR_AKAMAI.format(tribunal=tribunal, url=resp.url),
        )


# Marcas da página do desafio em JavaScript do F5 (TSPD), servida com HTTP 200
# e ``text/html`` no TRF6 (15/11/2026) e no TJRO (18/12/2026). As duas juntas:
# as páginas normais do TRF5, também atrás do F5, carregam o script
# ``/TSPD/?type=...`` sem o ``window["bobcmn"]`` do desafio.
_MARCAS_DESAFIO_F5 = (b"/TSPD/", b'window["bobcmn"]')


def conferir_desafio_f5(resp: requests.Response, tribunal: str, dica: str) -> None:
    """Levanta :class:`DesafioF5Error` se a resposta for o desafio em JavaScript do F5 (TSPD).

    Vai no ``on_response`` da requisição, para valer antes das novas
    tentativas: o perfil com ``expect_json=True`` repetiria o pedido ao
    firewall. O raspador não resolve o desafio.

    Args:
        resp: Resposta a conferir.
        tribunal: Sigla usada na mensagem do erro.
        dica: O que leva o portal do tribunal a desafiar e o que fazer, no fim
            da mensagem.

    Raises:
        DesafioF5Error: A resposta é a página do desafio.
    """
    if all(marca in resp.content for marca in _MARCAS_DESAFIO_F5):
        raise DesafioF5Error(tribunal, resp.url, dica)
