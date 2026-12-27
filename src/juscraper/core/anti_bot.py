"""Cabeçalhos de navegador e detecção do bloqueio da Akamai, do Cloudflare e do F5.

Os portais atrás da Akamai seguram sem resposta, ou bloqueiam, requisições que
não parecem de navegador. :data:`BROWSER_HEADERS` é o conjunto de cabeçalhos de
navegador da família ``_trf`` (PJe JSF), de que derivam os da API JSON do PJe
(``_pje_api``) e os do ``cjsg`` do TRF3.

O bloqueio vem como HTTP 403 e vale para a sessão (ou o IP, no ``Access
Denied``) inteira: retentar não adianta. :func:`check_bot_challenge` e :func:`guarda_akamai` reconhecem esse
403 no gancho ``on_response`` de
:meth:`~juscraper.core.http.HTTPScraper._request_with_retry` e levantam
:class:`~juscraper.core.exceptions.BotChallengeBlockedError` antes das novas
tentativas. Um 403 com outro corpo segue como erro HTTP comum.

O desafio do Cloudflare vem marcado num cabeçalho, com qualquer status:
:func:`conferir_desafio_cloudflare` o reconhece, também no ``on_response``.

O bot manager do F5 (TSPD) desafia com HTTP 200: :func:`conferir_desafio_f5`
reconhece a página do desafio, também no ``on_response``, e levanta
:class:`~juscraper.core.exceptions.DesafioF5Error`. O bloqueio dele no TRF5 é
outra página, também com HTTP 200: :func:`conferir_rejeicao_f5`.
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
    segue para o retry do ``HTTPScraper``. O sensor não é o bloqueio do IP, e a
    mensagem manda abrir o portal num navegador em vez de aguardar ou trocar de IP.

    Args:
        resp: Resposta a conferir.
        tribunal: Sigla usada na mensagem do erro.

    Raises:
        BotChallengeBlockedError: A resposta é um dos dois 403 da Akamai.
    """
    check_bot_challenge(resp, tribunal)
    if resp.status_code == 403 and _MARCA_SENSOR_AKAMAI in resp.content:
        # Em 23/12/2026, de IP residencial, o 1º grau do TRF3 deu esse 403 ao
        # curl_cffi e a um Chrome comum, e o 2º grau respondeu ao mesmo IP e
        # navegador (docs/setup.md, "Portais bloqueados").
        mensagem = (
            f"O bot manager (Akamai) do {tribunal} respondeu em {resp.url} com a página do sensor de bot "
            "(HTTP 403), um desafio em JavaScript que o juscraper não resolve. Abra o portal do "
            f"{tribunal} num navegador: se ali também der 403, o portal está fechado ao acesso público, "
            "e aguardar alguns minutos ou trocar de IP não resolve (veja \"Portais bloqueados\" no guia "
            "de instalação do juscraper); se abrir, relate o caso no repositório do juscraper."
        )
        raise BotChallengeBlockedError(tribunal, resp.url, bot_manager="Akamai", mensagem=mensagem)


def conferir_desafio_cloudflare(resp: requests.Response, tribunal: str) -> None:
    """Levanta :class:`BotChallengeBlockedError` no desafio do Cloudflare (``cf-mitigated: challenge``).

    O cabeçalho vale em qualquer status: o desafio já veio com 403 e pode vir com 503.

    Args:
        resp: Resposta a conferir.
        tribunal: Sigla usada na mensagem do erro.

    Raises:
        BotChallengeBlockedError: A resposta é o desafio; o ``cf-ray``, quando
            presente, vai em ``reference``.
    """
    if resp.headers.get("cf-mitigated") != "challenge":
        return
    # A saída do desafio não foi conferida em nenhum portal. Em 23/12/2026, o TRF1
    # desafiou o requests e não o curl_cffi, que o cposg dele já usa; em 24/12/2026,
    # o TJPB desafiava a home e não a API, no mesmo IP.
    ray_id = resp.headers.get("cf-ray")
    mensagem = (
        f"O Cloudflare do {tribunal} respondeu com um desafio (HTTP {resp.status_code}) em {resp.url}. "
        "O desafio só se resolve num navegador que executa JavaScript, o que o raspador não faz. "
        "Nenhuma saída foi conferida: aguardar, aumentar o sleep_time ou trocar de IP pode não bastar "
        "enquanto o Cloudflare desafiar essa conexão."
    )
    if ray_id:
        mensagem += f" Ray ID: {ray_id}."
    raise BotChallengeBlockedError(tribunal, resp.url, reference=ray_id, bot_manager="Cloudflare", mensagem=mensagem)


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


# A página "Requisição - Rejeitada" do F5 do TRF5, servida com HTTP 200 pelo ``pje.jfal.jus.br`` em 26/12/2026.
# Só a parte ASCII, que vale em qualquer codificação: a amostra gravada tem o UTF-8 codificado duas vezes.
_MARCA_DA_REJEICAO_F5 = b"Rejeitada</title>"
_SUPPORT_ID_F5 = re.compile(rb"support ID[^\d<]*(\d+)")


def conferir_rejeicao_f5(resp: requests.Response, tribunal: str) -> None:
    """Levanta :class:`BotChallengeBlockedError` se a resposta for a página "Requisição - Rejeitada" do F5.

    Vai no ``on_response`` da requisição. O portal a serve com HTTP 200 no
    lugar da resposta, e insistir só repete a recusa.

    Args:
        resp: Resposta a conferir.
        tribunal: Sigla usada na mensagem do erro.

    Raises:
        BotChallengeBlockedError: A resposta é a página de bloqueio; o support
            ID que ela mostra vai em ``reference``.
    """
    support_id = _SUPPORT_ID_F5.search(resp.content) if _MARCA_DA_REJEICAO_F5 in resp.content else None
    if support_id is None:
        return
    referencia = support_id.group(1).decode("ascii")
    raise BotChallengeBlockedError(
        tribunal,
        resp.url,
        reference=referencia,
        bot_manager="F5",
        mensagem=(
            f'O firewall (F5) do {tribunal} bloqueou a requisição em {resp.url} (página "Requisição - Rejeitada", '
            "com HTTP 200). Aguarde alguns minutos antes de tentar de novo; se o bloqueio continuar, o atendimento "
            f"do tribunal pede o support ID {referencia}."
        ),
    )
