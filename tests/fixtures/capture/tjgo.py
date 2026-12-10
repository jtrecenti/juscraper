"""Capture cjsg samples for TJGO.

Run from repo root::

    python -m tests.fixtures.capture.tjgo            # amostras com resultado
    python -m tests.fixtures.capture.tjgo turnstile  # resposta bloqueada
    TJGO_JSESSIONID=... python -m tests.fixtures.capture.tjgo atual

Saves raw HTML responses (Projudi) under ``tests/tjgo/samples/cjsg/``.
The Projudi search endpoint requires a GET on the form URL first to
prime session cookies; the POST returns ``iso-8859-1`` encoded HTML.

Desde 12/11/2026 (Projudi 3.194.1) o portal exige o token Cloudflare
Turnstile, e toda busca sem ele volta vazia: ``main`` confere cada página e,
se a busca com resultado voltar vazia, para sem gravar nada. ``turnstile``
grava só ``blocked_turnstile.html``, a resposta a "dano moral" sem o token;
se ela trouxer resultados, avisa e mantém o sample gravado, e se não for a
página da busca, para sem gravar.

``atual`` grava ``results_julgado_em_page_01.html`` (HTML atual do portal)
numa sessão que já passou pelo Turnstile. Faça uma busca no navegador,
resolva o widget e copie o cookie ``JSESSIONID`` de projudi.tjgo.jus.br para
``TJGO_JSESSIONID``: uma sessão autorizada aceita buscas sem token. O
balanceador do Projudi escolhe o servidor pelo cookie ``WIDPROP``, e sem ele
a requisição cai noutro servidor, que abre outra sessão; o script deriva o
``WIDPROP`` do sufixo ``:server-<id>`` do ``JSESSIONID``. Se a resposta
vier sem resultados, o script para sem gravar.
"""
import logging
import os
import re
import sys

import requests

from juscraper.courts.tjgo.client import TJGOScraper
from juscraper.courts.tjgo.download import _PAGINA_DA_BUSCA, SEARCH_URL, build_cjsg_payload
from juscraper.courts.tjgo.parse import n_resultados
from juscraper.courts.tjgo.schemas import InputCJSGTJGO
from juscraper.utils.pagination import exigir_pagina

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

USER_AGENT = TJGOScraper.USER_AGENT
COOKIE_DOMAIN = "projudi.tjgo.jus.br"
# ``JSESSIONID=<id>.cp09:server-cp09-1`` vem com ``WIDPROP=.cp09-1``.
_SERVIDOR_RE = re.compile(r":server-([\w-]+)$")

# (arquivo, pesquisa, página, se a busca traz resultados) de ``main``.
BUSCAS = (
    ("results_normal_page_01.html", "dano moral", 1, True),
    ("results_normal_page_02.html", "dano moral", 2, True),
    ("single_page.html", "usucapiao extraordinario predio rural familia", 1, True),
    ("no_results.html", "juscraper_probe_zero_hits_xyzqwe", 1, False),
)


def _post(session: requests.Session, pesquisa: str, page: int) -> bytes:
    body = build_cjsg_payload(InputCJSGTJGO(pesquisa=pesquisa), page)
    response = session.post(SEARCH_URL, data=body, timeout=90)
    response.raise_for_status()
    return response.content


def _n_itens(content: bytes) -> int:
    """Resultados da página da busca, conferida como no raspador (``PaginaInesperadaError`` se for outra)."""
    return n_resultados(exigir_pagina(content.decode("iso-8859-1"), _PAGINA_DA_BUSCA, url=SEARCH_URL)) or 0


def _gravar(filename: str, content: bytes) -> None:
    dump(samples_dir_for("tjgo", "cjsg") / filename, content)
    logger.info("[tjgo] wrote %s (bytes=%s)", filename, len(content))


def _session(jsessionid: str | None = None) -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    if jsessionid:
        servidor = _SERVIDOR_RE.search(jsessionid)
        if servidor is None:
            raise SystemExit(
                "[tjgo] TJGO_JSESSIONID sem o sufixo ':server-<id>'; copie o valor inteiro do cookie."
            )
        session.cookies.set("JSESSIONID", jsessionid, domain=COOKIE_DOMAIN, path="/")
        session.cookies.set("WIDPROP", f".{servidor.group(1)}", domain=COOKIE_DOMAIN, path="/")
    # Prime cookies — Projudi requires the GET before the POST.
    session.get(SEARCH_URL, timeout=60)
    return session


def capture_turnstile() -> None:
    """Grava ``blocked_turnstile.html``, a busca por "dano moral" sem o token Turnstile, que volta vazia.

    "dano moral" sempre tem resultados, então a página da busca sem nenhum é o
    bloqueio. Se vierem resultados, o portal deixou de exigir o token: avisa e
    o sample gravado fica como está.

    Raises:
        requests.HTTPError: Status de erro (4xx ou 5xx).
        PaginaInesperadaError: A resposta não é a página da busca (manutenção,
            erro); nada é gravado.
    """
    content = _post(_session(), "dano moral", 1)
    n_itens = _n_itens(content)
    if n_itens:
        logger.warning(
            "[tjgo] a busca sem o token Turnstile trouxe %d resultado(s): o portal deixou de exigir o token; "
            "blocked_turnstile.html fica como está",
            n_itens,
        )
        return
    _gravar("blocked_turnstile.html", content)


def capture_atual() -> None:
    """Capture the current portal HTML using a session already past Turnstile."""
    jsessionid = os.environ.get("TJGO_JSESSIONID", "").strip().strip("\"'")
    if not jsessionid:
        raise SystemExit("[tjgo] defina TJGO_JSESSIONID com o cookie de uma sessão autorizada.")
    session = _session(jsessionid)
    # Uma sessão expirada volta com outro JSESSIONID no Set-Cookie do GET.
    if any(c.name == "JSESSIONID" and c.value != jsessionid for c in session.cookies):
        raise SystemExit("[tjgo] o portal abriu outra sessão: a de TJGO_JSESSIONID expirou.")
    content = _post(session, "dano moral", 1)
    if not _n_itens(content):
        raise SystemExit(
            "[tjgo] a busca voltou sem resultados: a sessão não passou pelo Turnstile. Nada foi gravado."
        )
    _gravar("results_julgado_em_page_01.html", content)


def main() -> None:
    """Capture cjsg HTML samples for TJGO; nada é gravado antes de todas as páginas serem conferidas."""
    session = _session()
    arquivos = {}
    for filename, pesquisa, page, com_resultados in BUSCAS:
        content = _post(session, pesquisa, page)
        if bool(_n_itens(content)) != com_resultados:
            veio = "voltou sem resultados (o portal exige o token Turnstile)" if com_resultados else "trouxe resultados"
            raise SystemExit(f"[tjgo] {filename}: a busca {veio}. Nada foi gravado.")
        arquivos[filename] = content
    for filename, content in arquivos.items():
        _gravar(filename, content)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["turnstile"]:
        capture_turnstile()
    elif sys.argv[1:] == ["atual"]:
        capture_atual()
    else:
        main()
